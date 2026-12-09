"""Trusted boundaries for the legacy SDK's missing unverified submission route."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

spec=importlib.util.spec_from_file_location('unverified_client',Path(__file__).resolve().parents[1]/'scripts/deepseek_unverified_client.py')
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class UnverifiedClientTests(unittest.TestCase):
    def test_only_explicit_unverified_packets_are_admitted(self):
        valid={'verification':None,'test_commands':[],
               'constraints':['LEAD_VERIFICATION_REQUIRED: Browser profile is unavailable.']}
        mod.ensure_unverified(SimpleNamespace(**valid))
        for change in [{'verification':{'kind':'python-unittest'}},
                       {'test_commands':[['python','-c','unsafe()']]},
                       {'constraints':[]},
                       {'constraints':['LEAD_VERIFICATION_REQUIRED:   ']}]:
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    mod.ensure_unverified(SimpleNamespace(**{**valid,**change}))

    def test_proposal_is_review_required_and_failures_are_not_passed(self):
        self.assertEqual(mod.proposal_exit_code(False,{'status':'proposed','verification':None}),3)
        for is_error,result in [(True,{'status':'proposed','verification':None}),
                                (False,{'status':'provider_error','verification':None}),
                                (False,{'status':'rejected','verification':None}),
                                (False,{'status':'proposed','verification':{'status':'passed'}})]:
            with self.subTest(result=result):
                self.assertEqual(mod.proposal_exit_code(is_error,result),1)

if __name__=='__main__': unittest.main()
