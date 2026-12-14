import unittest
from modules.company_policy import matching_policies, company_policy, POLICIES
from modules.ui import navigation
from starlette.requests import Request

class CompanyPolicyTests(unittest.TestCase):
    def test_all(self):
        self.assertEqual(len(matching_policies('')), 8)
    def test_search(self):
        self.assertIn('ES-P04', [p[0] for p in matching_policies('RETURN')])
        self.assertIn('ES-P02', [p[0] for p in matching_policies('વસૂલાત')])
        self.assertIn('ES-P03', [p[0] for p in matching_policies('demo technician')])
        self.assertEqual(matching_policies('xyz-no-match'), [])
    def test_login_required(self):
        req = Request({'type':'http','session':{}})
        self.assertEqual(company_policy(req, '').status_code, 303)
    def test_safe_search(self):
        req = Request({'type':'http','session':{'user_id':1}})
        response = company_policy(req, '<script>')
        self.assertNotIn(b'value="<script>"', response.body)
        self.assertIn(b'&lt;script&gt;', response.body)
    def test_navigation(self):
        html = navigation('/company-policy', 'Employee', 'SALES')
        self.assertIn('href="/company-policy" class="active"', html)
        self.assertIn('value="/company-policy" selected', html)
