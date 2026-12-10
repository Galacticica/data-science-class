"""Boundary checks for external rating data and MDBList request failures."""
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from enrich_mdblist import MDBListClient, MDBListStopped, critic_score
from resolve_rating_ids import lookup


class Response(io.BytesIO):
    headers = {'X-RateLimit-Remaining': '998'}


class MDBListTests(unittest.TestCase):
    def test_audience_and_aggregate_cannot_become_critic_score(self):
        self.assertIsNone(critic_score({'score': 90, 'ratings': [{'source': 'audience', 'value': 92}]}))

    def test_zero_is_a_valid_critic_score(self):
        self.assertEqual(critic_score({'ratings': [{'source': 'tomatoes', 'value': 0}]}), 0)

    def test_missing_invalid_and_nonfinite_scores_are_rejected(self):
        for value in (None, True, -1, 101, 'NaN', 'Infinity', 'N/A'):
            with self.subTest(value=value):
                self.assertIsNone(critic_score({'ratings': [{'source': 'tomatoes', 'value': value}]}))

    def test_reordered_batch_is_matched_by_id(self):
        payload = [{'type': 'movie', 'ids': {'imdb': 'tt002'}}, {'type': 'movie', 'ids': {'imdb': 'tt001'}}]
        with patch('enrich_mdblist.urllib.request.urlopen', return_value=Response(json.dumps(payload).encode())):
            result = MDBListClient('test-only-key', 1).fetch_batch('imdb', ['tt001', 'tt002'])
        self.assertEqual(result['tt001']['ids']['imdb'], 'tt001')

    def test_unexpected_id_rejects_entire_batch(self):
        payload = [{'type': 'movie', 'ids': {'imdb': 'tt999'}}]
        with patch('enrich_mdblist.urllib.request.urlopen', return_value=Response(json.dumps(payload).encode())):
            with self.assertRaises(MDBListStopped):
                MDBListClient('test-only-key', 1).fetch_batch('imdb', ['tt001'])

    def test_quota_stops_without_retrying_or_printing_key(self):
        error = urllib.error.HTTPError('https://api.mdblist.com/?apikey=test-only-key', 429, 'Too Many Requests', {'Retry-After': '120'}, None)
        with patch('enrich_mdblist.urllib.request.urlopen', side_effect=error) as request:
            with self.assertRaises(MDBListStopped) as caught:
                MDBListClient('test-only-key', 3).fetch_batch('imdb', ['tt001'])
        self.assertEqual(request.call_count, 1)
        self.assertNotIn('test-only-key', str(caught.exception))

    def test_title_search_does_not_assign_a_different_year(self):
        payload = {'results': [{'id': 1, 'title': 'Example', 'release_date': '1999-01-01'}], 'total_pages': 1}
        with patch('resolve_rating_ids.get_json', return_value=payload):
            self.assertEqual(lookup({'Movie':'Example','Year':'2000'},'test-only-key')['LookupID'], '')

    def test_ambiguous_title_search_does_not_assign_an_id(self):
        payload = {'results': [{'id': i, 'title': 'Example', 'release_date':'2000-01-01'} for i in [1,2]], 'total_pages': 1}
        with patch('resolve_rating_ids.get_json', return_value=payload):
            self.assertEqual(lookup({'Movie':'Example','Year':'2000'},'test-only-key')['LookupID'], '')

    def test_search_accepts_unique_exact_unicode_title_and_year(self):
        payload = {'results': [{'id': 42, 'title': '東京', 'release_date':'2000-01-01'}], 'total_pages': 1}
        with patch('resolve_rating_ids.get_json', return_value=payload):
            self.assertEqual(lookup({'Movie':'東京','Year':'2000'},'test-only-key')['LookupID'], '42')


if __name__ == '__main__':
    unittest.main()
