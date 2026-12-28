from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from scripts.http_map_server import handler_for
from scripts.parking_intent import ParkingIntentError, interpret_request
from src.map_processing.map_config import DEFAULT_MAP
from test_live_parking import write_live_map


def gateway_response(connection, result):
    response = connection.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps({'choices': [{'message': {'content': json.dumps(result)}}]}).encode()
    return response


def condition_for(*preferences, parking_type='normal', excluded=(), rank=1, scope='free'):
    return {'parking_type': parking_type, 'preferences': list(preferences),
            'excluded_space_ids': list(excluded), 'rank': rank, 'rank_scope': scope}


class ParkingIntentTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.env = root / '.env'
        self.env.write_text('MINDLOGIC_API_KEY=test-key\nMINDLOGIC_MODEL=gpt-6.1-terra\n', encoding='utf-8')
        self.enterContext(patch.dict('os.environ', {}, clear=True))
        self.connection = self.enterContext(patch('scripts.parking_intent.HTTPSConnection'))
        self.types = {'space_2': 'normal', 'space_3': 'accessible'}

    def interpret(self, text):
        return interpret_request(text, self.types, env_path=self.env)

    def test_structured_request_maps_named_slot_using_map_type(self):
        gateway_response(self.connection, {'status': 'matched', **condition_for(parking_type=None),
                                           'parking_space_id': 'space_3'})
        self.assertEqual(self.interpret('P3에 주차해 줘'), {'status': 'matched', 'parking_space_id': 'space_3',
                         'parking_condition': condition_for(parking_type='accessible')})
        method, path, body, headers = self.connection.return_value.request.call_args.args
        self.assertEqual((method, path), ('POST', '/v1/gateway/chat/completions/'))
        self.assertEqual(headers['Authorization'], 'Bearer test-key')
        data = json.loads(body)
        self.assertEqual(data['model'], 'gpt-6.1-terra')
        self.assertTrue(data['response_format']['json_schema']['strict'])
        self.assertEqual(data['messages'][-1], {'role': 'user', 'content': 'P3에 주차해 줘'})

    def test_ambiguous_or_unsupported_results_never_choose_defaults(self):
        for status in ('clarify', 'unsupported'):
            with self.subTest(status=status):
                gateway_response(self.connection, {'status': status, **condition_for(parking_type=None),
                                                   'parking_space_id': None})
                self.assertEqual(self.interpret('주차해 줘'), {'status': status})

    def test_facility_and_space_type_are_independent(self):
        for text, preference, parking_type in (('B 건물과 가까운 일반석', 'building_b', 'normal'),
                                                ('출구 가까운 장애인석', 'exit', 'accessible')):
            with self.subTest(text=text):
                condition = condition_for(preference, parking_type=parking_type)
                gateway_response(self.connection, {'status': 'matched', **condition, 'parking_space_id': None})
                self.assertEqual(self.interpret(text), {'status': 'matched', 'parking_condition': condition,
                                                        'parking_space_id': None})

    def test_invalid_ids_and_conflicting_fields_are_rejected(self):
        for preference, parking_type, space_id in (('imagined', 'normal', None), (None, None, 'space_99'),
                                                   ('exit', 'imagined', None), (None, None, None)):
            with self.subTest(preference=preference, parking_type=parking_type, space_id=space_id):
                preferences = [] if preference is None else [preference]
                gateway_response(self.connection, {'status': 'matched', **condition_for(*preferences, parking_type=parking_type),
                                                   'parking_space_id': space_id})
                with self.assertRaises(ParkingIntentError) as failure:
                    self.interpret('P2에 주차해 줘')
                self.assertEqual(failure.exception.status, 502)
        gateway_response(self.connection, {'status': 'matched', **condition_for(),
                                           'parking_space_id': 'space_3'})
        self.assertEqual(self.interpret('P3 일반석'), {'status': 'unsupported'})

    def test_ordered_preferences_exclusions_and_rank_are_validated(self):
        condition = condition_for('building_b', 'exit', excluded=('space_2',), rank=2, scope='all')
        result = {'status': 'matched', **condition, 'parking_space_id': None}
        gateway_response(self.connection, result)
        self.assertEqual(self.interpret('P2 빼고 B에 가까운 순, 동률이면 출구 기준으로 전체 2위가 비어 있으면 가 줘'),
                         {'status': 'matched', 'parking_condition': condition, 'parking_space_id': None})
        for invalid in ({'rank': True}, {'rank': 0}, {'rank_scope': 'occupied'},
                        {'preferences': ['exit', 'exit']}, {'excluded_space_ids': ['space_99']}):
            with self.subTest(invalid=invalid), self.assertRaises(ParkingIntentError):
                gateway_response(self.connection, {**result, **invalid})
                self.interpret('B 건물 두 번째 가까운 일반석')

    def test_malformed_json_and_gateway_errors_never_return_provider_content(self):
        response = gateway_response(self.connection, {})
        response.read.return_value = b'private provider details'
        for http_status, expected in ((200, 502), (401, 502), (429, 429), (503, 502)):
            with self.subTest(http_status=http_status):
                response.status = http_status
                with self.assertRaises(ParkingIntentError) as failure:
                    self.interpret('출구 가까운 일반석')
                self.assertEqual(failure.exception.status, expected)
                self.assertNotIn('private provider details', str(failure.exception))
        self.connection.return_value.request.side_effect = TimeoutError
        with self.assertRaises(ParkingIntentError) as failure:
            self.interpret('출구 가까운 일반석')
        self.assertEqual(failure.exception.status, 504)

    def test_missing_key_and_untrusted_url_do_not_open_connection(self):
        for settings in ('MINDLOGIC_API_KEY=\n', 'MINDLOGIC_API_KEY=test-key\nMINDLOGIC_BASE_URL=https://example.invalid\n'):
            with self.subTest(settings=settings):
                self.env.write_text(settings, encoding='utf-8')
                with self.assertRaises(ParkingIntentError) as failure:
                    self.interpret('출구 가까운 일반석')
                self.assertEqual(failure.exception.status, 503)
        self.connection.assert_not_called()


class ParkingIntentHttpTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        maps = self.root / 'maps'
        self.report = write_live_map(maps)
        self.interpret = self.enterContext(patch('scripts.http_map_server.interpret_request'))
        self.interpret.return_value = {'status': 'matched', 'parking_space_id': 'space_2',
                                       'parking_condition': {'preference': 'any', 'parking_type': 'normal'}}
        self.enterContext(patch('src.rover_control.live_parking.LiveParking.FREE_CONFIRM_SECONDS', 0))
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(
            self.root, maps, DEFAULT_MAP.label_path, self.root / 'mapping.json',
            aruco_output_path=self.root / 'aruco.json', arrival_output_path=self.root / 'arrival.json',
            occupancy_output_path=self.root / 'occupancy.json'))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f'http://127.0.0.1:{server.server_port}'

    def request(self, path, data=None, **headers):
        body = json.dumps(data).encode() if data is not None else None
        with urlopen(Request(self.url + path, body, {'Content-Type': 'application/json', **headers}), timeout=5) as response:
            return json.load(response)

    def test_interpretation_never_starts_and_existing_start_rechecks_occupancy(self):
        capture = self.report['capture_id']
        result = self.request('/api/parking-intent', {'text': 'P2에 주차해 줘', 'capture_id': capture})
        self.assertEqual(result['capture_id'], capture)
        self.assertEqual(self.interpret.call_args.args[1]['space_3'], 'accessible')
        self.assertEqual(self.request('/api/arrival-test')['status'], 'idle')
        start = {field: result[field] for field in ('parking_condition', 'parking_space_id', 'capture_id')}
        with self.assertRaises(HTTPError) as unavailable:
            self.request('/api/arrival-test/start', start)
        self.assertEqual(unavailable.exception.code, 400)
        snapshot = {key: self.report[key] for key in ('capture_id', 'map_id', 'map_image_sha256',
                                                      'id_assignment_revision', 'camera_source')}
        snapshot['schema_version'] = '0.1-draft'
        snapshot['spaces'] = [{'parking_space_id': 'space_2', 'status': 'free', 'confidence': 1.0}]
        captured = datetime.now(timezone.utc) - timedelta(milliseconds=150)
        for index in range(3):
            snapshot['observed_at'] = (captured + timedelta(milliseconds=index * 20)).isoformat()
            self.request('/api/parking-occupancy', snapshot)
        started = self.request('/api/arrival-test/start', start)
        self.assertEqual(started['status'], 'waiting_for_tracking')
        self.assertEqual(started['parking_space_id'], 'space_2')
        self.assertEqual(started['requested_parking_space_id'], 'space_2')

    def test_new_combination_previews_latest_free_normal_slot_and_rechecks_at_start(self):
        capture = self.report['capture_id']
        condition = condition_for('building_b', 'exit', excluded=('space_1',))
        self.interpret.return_value = {'status': 'matched', 'parking_condition': condition, 'parking_space_id': None}
        snapshot = {key: self.report[key] for key in ('capture_id', 'map_id', 'map_image_sha256',
                                                      'id_assignment_revision', 'camera_source')}
        snapshot['schema_version'] = '0.1-draft'
        captured = datetime.now(timezone.utc) - timedelta(seconds=1)
        for batch, (fourth, fifth) in enumerate((('occupied', 'free'), ('free', 'free'), ('free', 'occupied'))):
            snapshot['spaces'] = [{'parking_space_id': f'space_{i}', 'status': status, 'confidence': 1.0}
                                  for i, status in ((3, 'free'), (4, fourth), (5, fifth))]
            for index in range(3):
                snapshot['observed_at'] = (captured + timedelta(milliseconds=(batch * 3 + index) * 20)).isoformat()
                self.request('/api/parking-occupancy', snapshot)
            if batch == 0:
                result = self.request('/api/parking-intent', {'text': 'B 건물과 가까운 일반석', 'capture_id': capture})
                self.assertEqual(result['parking_condition'], condition)
                self.assertEqual(result['preview']['parking_space_id'], 'space_5')
                self.assertEqual(self.request('/api/arrival-test')['status'], 'idle')
            elif batch == 1:
                path = '/api/arrival-tests?' + urlencode({'capture_id': capture, 'parking_condition': json.dumps(condition)})
                self.assertEqual(self.request(path)['intent_preview']['parking_space_id'], 'space_4')
                self.assertEqual(self.request(path + '&confirmed_space_id=space_5')['intent_preview']['parking_space_id'], 'space_5')
                # 이전 버전의 단일 시설 기준 쿼리도 유지한다.
                legacy = f'/api/arrival-tests?capture_id={capture}&preference=building_b&parking_type=normal'
                self.assertEqual(self.request(legacy)['intent_preview']['parking_space_id'], 'space_4')
                start = {'capture_id': capture, 'parking_condition': condition, 'expected_parking_space_id': 'space_5'}
                started = self.request('/api/arrival-test/start', start)
                self.assertEqual(started['case_id'], 'intent_building_b_normal')
                self.assertEqual(started['parking_space_id'], 'space_5')
            else:
                updated = self.request('/api/arrival-test')
                self.assertEqual(updated['parking_space_id'], 'space_4')
                self.assertEqual(updated['parking_condition'], condition)
                with self.assertRaises(HTTPError) as changed:
                    self.request('/api/arrival-test/start', start)
                self.assertIn('후보가 달라졌습니다', json.load(changed.exception)['error'])

    def test_stale_capture_and_third_party_origin_do_not_call_gateway(self):
        for capture, origin, expect in (('old-capture', self.url, 409),
                                        (self.report['capture_id'], 'https://example.invalid', 403)):
            with self.subTest(origin=origin), self.assertRaises(HTTPError) as rejected:
                self.request('/api/parking-intent', {'text': 'P2', 'capture_id': capture}, Origin=origin)
            self.assertEqual(rejected.exception.code, expect)
        self.interpret.assert_not_called()

    def test_map_change_during_gateway_request_discards_result(self):
        capture = self.report['capture_id']
        with patch('src.rover_control.live_parking.LiveParking.space_types',
                   side_effect=[(capture, {'space_2': 'normal'}), ('new-capture', {'space_2': 'normal'})]), \
                self.assertRaises(HTTPError) as changed:
            self.request('/api/parking-intent', {'text': 'P2', 'capture_id': capture})
        self.assertEqual(changed.exception.code, 409)
        self.assertEqual(self.request('/api/arrival-test')['status'], 'idle')
