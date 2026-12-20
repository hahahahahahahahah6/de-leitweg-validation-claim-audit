import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from de_leitweg_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Leitweg-ID', 'Leitweg ID', 'DE Leitweg', 'DE Leitweg-ID', 'German Leitweg-ID', 'German e-invoice routing identifier'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate routing identifier', 'We check buyer reference', 'Leitweg-ID support'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate Leitweg-ID\n```\n~~~\ncheck German Leitweg-ID\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.de.leitweg\nstdnum.de.leitweg.validate(x)', 'import stdnum.de.leitweg as c\nc.is_valid(x)', 'from stdnum.de import leitweg\nleitweg.validate(x)', 'from stdnum.de import leitweg as c\nc.validate(x)', 'from stdnum.de.leitweg import validate as v\nv(x)', 'validate_de_leitweg(x)', 'is_valid_leitweg(x)', 'check_leitweg_id(x)', 'verify_german_leitweg_id(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.de.leitweg import validate\nvalidate = other\nvalidate(x)', 'from stdnum.de import leitweg as c\nc = other\nc.validate(x)', 'import stdnum.de.idnr\nstdnum.de.idnr.validate(x)', 'from stdnum.de.vat import validate as validate_de_leitweg\nvalidate_de_leitweg(x)', 'import stdnum.de.stnr as c\nc.validate(x)', 'from stdnum.de import handelsregisternummer as c\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Leitweg-ID.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.de.leitweg import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'de_leitweg_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-de-leitweg-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Leitweg-ID.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.de.leitweg import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-de-leitweg-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Leitweg-ID.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'de_leitweg_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        result = subprocess.run([sys.executable, '-m', 'de_leitweg_validation_claim_audit', 'audit', str(ROOT)], env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.de import leitweg as m
        for name in ('validate', 'is_valid', 'compact'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('format', 'calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask', 'get_state'):
            self.assertFalse(hasattr(m, name))

    def test_values(self):
        from stdnum.de import leitweg as m
        for value in ('991-03730-19', ' 991-03730-19 ', '01-123-27', '99-ABC-16', '11-XYZ123-93'):
            with self.subTest(value=value):
                self.assertEqual(m.validate(value), value.strip())
                self.assertTrue(m.is_valid(value))
        self.assertEqual(m.compact('991 03730 19'), '991 03730 19')
        self.assertEqual(m.compact(' 991-abc-19 '), '991-ABC-19')
        self.assertEqual(m.compact(' 991_abc-19 '), '991_ABC-19')

    def test_errors(self):
        from stdnum.de import leitweg as m
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        for error, values in ((InvalidChecksum, ('991-03730-18', '991--19')), (InvalidFormat, ('1-03730-19', '9910373019', '991-03730-1', '991-03730-199')), (InvalidComponent, ('17-123-45', '00-123-45')), (InvalidLength, ('', 'abc'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
