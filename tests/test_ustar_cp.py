'''
For license information:
see LICENSE file or headers in oneflux.__init__.py

Tests of the Python ustar_cp step (oneflux_steps.ustar_cp) and of its pipeline wrapper (the step lives in oneflux_steps/ustar_cp)

@author: Carlo Trotta
@contact: carlo.trotta@cmcc.it
@date: 2026-10-21
'''
import io
import os
import shutil
import tempfile
import unittest

import numpy as np

from context import oneflux
from oneflux_steps.ustar_cp import run_ustar_cp, DEFAULT_SEED
from oneflux_steps.ustar_cp.matlab_compat import colon, prctile

THRESHOLD = 0.3


def write_synthetic_input(folder, n=17520, seed=0):
    '''Site-year with a known u* threshold: NEE rises with u* up to 0.3 m/s and is flat above'''
    rng = np.random.RandomState(seed)
    k = np.arange(n)
    hour = (k % 48) / 2.0
    doy = k // 48
    rg = 600 * np.maximum(0, np.sin(2 * np.pi * (hour - 6) / 24.0))
    ta = 10 + 8 * np.sin(2 * np.pi * (doy - 110) / 365.0) + 2 * rng.randn(n)
    ustar = rng.uniform(0.02, 1.0, n)
    resp = 3 * np.exp(0.08 * (ta - 10)) # respiration depends on temperature
    nee = resp * np.minimum(ustar / THRESHOLD, 1) + 0.4 * rng.randn(n)
    header = ['site,XX-Syn', 'year,2001', 'lat,45.0', 'lon,10.0',
              'timezone,200101010030,1', 'htower,200101010000,20',
              'timeres,halfhourly', 'sc_negl,0',
              'notes,first note, with a comma', 'notes,second note',
              'TIMESTAMP_START,USTAR,NEE,TA,SW_IN']
    with io.open(os.path.join(folder, 'XX-Syn_qca_ustar_2001.csv'), 'w', encoding='latin-1', newline='\n') as f:
        f.write(u'\n'.join(header) + u'\n')
        for i in range(n):
            f.write(u'%d,%.4f,%.4f,%.3f,%.2f\n' % (200101010000 + i, ustar[i], nee[i], ta[i], rg[i]))


def read_output(path):
    with io.open(path, 'r', encoding='latin-1') as f:
        return f.read().split('\n')


class MatlabCompatTest(unittest.TestCase):
    def test_colon_follows_matlab_rounding(self):
        '''values from MATLAB R2018a (checked for n=2..500): the middle element of 0:(100/n):100 is exactly 50'''
        for n, step in ((44, 2.272727272727273), (78, 1.2820512820512822), (194, 0.5154639175257731)):
            v = colon(0.0, 100.0 / n, 100.0)
            self.assertEqual(len(v), n + 1)
            self.assertEqual(v[n // 2], 50.0)
            self.assertEqual(v[-1], 100.0)
            self.assertEqual(v[2], 2 * step)

    def test_prctile(self):
        np.testing.assert_allclose(prctile([1, 2, 3, 4, 5], [0, 25, 50, 75, 100]), [1, 1.75, 3, 4.25, 5])
        self.assertEqual(prctile([0.1, 0.2, 0.2, 0.2, 0.3, 0.7], [100.0 * (3 - 0.5) / 6])[0], 0.2)
        self.assertTrue(np.isnan(prctile([1.0, 2.0], [np.nan])[0]))

    def test_bootstrap_indices_reproduce_matlab_rng(self):
        '''MATLAB: rng(1,'twister'); it = sort(randi(17520,17520,1)); values checked in MATLAB R2018a'''
        import oneflux_steps.ustar_cp.cpdBootstrapUStarTh4Season20100901 as B
        from oneflux_steps.ustar_cp.cpdEvaluateUStarTh4Season20100901 import newStats
        nt = 17520
        drawn = []

        def fake_evaluate(t, NEE, uStar, T, fNight, cSiteYr):
            drawn.append(np.asarray(t).astype(int)) # t = 1..nt, so t[it] are the indices
            return np.full((4, 8), np.nan), newStats((4, 8)), np.full((4, 8), np.nan), newStats((4, 8))

        real = B.cpdEvaluateUStarTh4Season20100901
        B.cpdEvaluateUStarTh4Season20100901 = fake_evaluate
        try:
            ones = np.ones(nt)
            B.cpdBootstrapUStarTh4Season20100901(np.arange(1.0, nt + 1), ones, ones, ones, np.ones(nt, bool), 'x', 2, rng=1)
        finally:
            B.cpdEvaluateUStarTh4Season20100901 = real
        self.assertEqual(drawn[0][:6].tolist(), [1, 2, 2, 3, 3, 6])
        self.assertEqual(drawn[0][-4:].tolist(), [17511, 17513, 17516, 17518])
        self.assertEqual(int(drawn[0].sum()), 153588676)
        self.assertEqual(int(drawn[1].sum()), 153306081) # second replica of the stream

    def test_default_seed_is_matlab_default_state(self):
        '''MATLAB starts from the Mersenne Twister seeded with 5489: first rand() is 0.8147...'''
        self.assertEqual(DEFAULT_SEED, 5489)
        self.assertAlmostEqual(np.random.RandomState(DEFAULT_SEED).random_sample(), 0.8147236863931789, places=15)


class RunUstarCPTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.indir = os.path.join(self.tmp, 'in')
        self.outdir = os.path.join(self.tmp, 'out')
        os.makedirs(self.indir)
        write_synthetic_input(self.indir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_output_format_threshold_and_log(self):
        log_file = os.path.join(self.tmp, 'report.txt')
        self.assertEqual(run_ustar_cp(self.indir, self.outdir, log_file=log_file, nboot=10, seed=3), 0)
        lines = read_output(os.path.join(self.outdir, 'XX-Syn_uscp_2001.txt'))
        values = [float(v) for v in lines[:10]]
        self.assertLess(abs(np.median(values) - THRESHOLD), 0.08)
        # same layout as the MATLAB program: values, blank line, ';' lines with the notes
        self.assertEqual(lines[10], '')
        self.assertTrue(lines[11].startswith(';processed with ustar_mp 1.0 on '))
        self.assertEqual(lines[12:14], [u';first note, with a comma', u';second note'])
        with io.open(log_file, 'r', encoding='utf-8') as f:
            log_text = f.read()
        self.assertIn('Ustar Threshold Computation by Alan Barr', log_text)
        self.assertIn('ok', log_text)

    def test_default_seed_gives_reproducible_results(self):
        out2 = os.path.join(self.tmp, 'out2')
        run_ustar_cp(self.indir, self.outdir, nboot=5)
        run_ustar_cp(self.indir, out2, nboot=5)
        a = read_output(os.path.join(self.outdir, 'XX-Syn_uscp_2001.txt'))[:5]
        b = read_output(os.path.join(out2, 'XX-Syn_uscp_2001.txt'))[:5]
        self.assertEqual(a, b)

    def test_too_little_night_data_fails_without_output(self):
        short = os.path.join(self.tmp, 'short')
        os.makedirs(short)
        write_synthetic_input(short, n=5000) # < 4000 valid night records
        self.assertEqual(run_ustar_cp(short, self.outdir, nboot=3, seed=1), 1)
        self.assertFalse(os.path.exists(os.path.join(self.outdir, 'XX-Syn_uscp_2001.txt')))


class PipelineUstarCPTest(unittest.TestCase):
    '''PipelineUstarCP with a minimal stand-in for the Pipeline object'''
    class FakeQC(object):
        def __init__(self, qc_auto_dir):
            self.qc_auto_dir = qc_auto_dir
        def post_validate(self):
            pass

    class FakePipeline(object):
        def __init__(self, data_dir, qc_auto_dir, configs):
            self.configs = configs
            self.data_dir = data_dir
            self.tool_dir = data_dir
            self.siteid = 'XX-Syn'
            self.run_id = 'testrun'
            self.simulation = False
            self.qc_auto = PipelineUstarCPTest.FakeQC(qc_auto_dir)

    def setUp(self):
        try:
            from oneflux.pipeline.wrappers import PipelineUstarCP
        except ImportError as e: # pipeline dependencies (pandas...) not installed
            self.skipTest('pipeline wrappers not importable: {e}'.format(e=e))
        self.PipelineUstarCP = PipelineUstarCP
        self.tmp = tempfile.mkdtemp()
        self.qc_dir = os.path.join(self.tmp, '02_qc_auto')
        os.makedirs(self.qc_dir)
        write_synthetic_input(self.qc_dir)

    def tearDown(self):
        shutil.rmtree(getattr(self, 'tmp', ''), ignore_errors=True)

    def test_step_runs_in_python_and_needs_no_mcr(self):
        pipe = self.FakePipeline(self.tmp, self.qc_dir, {'ustar_cp_nboot': 10, 'ustar_cp_seed': 3})
        step = self.PipelineUstarCP(pipe)
        step.run()
        cpdir = os.path.join(self.tmp, '05_ustar_cp')
        self.assertTrue(os.path.isfile(os.path.join(cpdir, 'XX-Syn_uscp_2001.txt')))
        self.assertTrue(os.path.isfile(os.path.join(cpdir, 'input', 'XX-Syn_qca_ustar_2001.csv')))
        self.assertTrue(os.path.isfile(os.path.join(cpdir, 'report_testrun.txt')))

    def test_cp_seed_is_fixed_by_default_and_can_be_changed(self):
        '''default: 5489 (MATLAB's default state, reproduces the original compiled program), same at every run'''
        pipe = self.FakePipeline(self.tmp, self.qc_dir, {})
        self.assertEqual(self.PipelineUstarCP(pipe).ustar_cp_seed, DEFAULT_SEED)
        self.assertEqual(self.PipelineUstarCP(pipe).ustar_cp_seed, 5489)
        pipe = self.FakePipeline(self.tmp, self.qc_dir, {'ustar_cp_seed': 3})
        self.assertEqual(self.PipelineUstarCP(pipe).ustar_cp_seed, 3)

    def test_same_seed_gives_same_output_and_other_seed_other_output(self):
        outs = []
        for i, seed in enumerate((3, 3, 4)):
            tmp = os.path.join(self.tmp, 'run{i}'.format(i=i))
            os.makedirs(tmp)
            pipe = self.FakePipeline(tmp, self.qc_dir, {'ustar_cp_nboot': 20, 'ustar_cp_seed': seed})
            self.PipelineUstarCP(pipe).run()
            with io.open(os.path.join(tmp, '05_ustar_cp', 'XX-Syn_uscp_2001.txt'), encoding='utf-8') as f:
                outs.append([l for l in f.read().splitlines() if not l.startswith(';processed')])
        self.assertEqual(outs[0], outs[1])
        self.assertNotEqual(outs[0], outs[2])

if __name__ == '__main__':
    unittest.main()
