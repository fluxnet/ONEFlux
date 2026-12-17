'''
oneflux_steps.ustar_cp

For license information:
see LICENSE file or headers in oneflux.__init__.py

Python implementation of the Change Point (CP) detection method for USTAR
threshold estimation (A. Barr; 4-season change-point bootstrap based on Lund
and Reeves 2002 and Wang 2003), translated from the original MATLAB code, which this implementation
replaces (MATLAB / MATLAB Compiler Runtime no longer needed).  Same input (*_qca_ustar_*.csv from qc_auto) and output
(<site>_uscp_<year>.txt) files.

Each .m file has a Python counterpart with the same name and flow:
    launch.m                                -> launch.py
    cpdBootstrapUStarTh4Season20100901.m    -> cpdBootstrapUStarTh4Season20100901.py
    cpdEvaluateUStarTh4Season20100901.m     -> cpdEvaluateUStarTh4Season20100901.py
    cpdFindChangePoint20100901.m            -> cpdFindChangePoint20100901.py
    cpdFmax2pCp2.m, cpdFmax2pCp3.m          -> cpdFmax2p.py
    cpdAssignUStarTh20100901.m              -> cpdAssignUStarTh20100901.py
    fc*.m, mydatevec.m                      -> fc_helpers.py
    MATLAB built-ins (prctile, datenum...)  -> matlab_compat.py

With the default random seed the program uses the same random numbers as the
compiled MATLAB program (MATLAB's default Mersenne Twister state, files of a
site processed in file-name order) and, using the arithmetic of MATLAB R2018a
(prctile, sequential sums), reproduces its files: identical value by value in all
the 314 successful site-years of a 602 site-year ICOS run.
Plotting code of the original (fPlot) is not translated.

@author: Carlo Trotta
@contact: carlo.trotta@cmcc.it
@date: 2026-10-21
'''
import io
import sys

from .launch import launch as _launch, DEFAULT_SEED

__all__ = ['run_ustar_cp', 'DEFAULT_SEED']


class _LogStream(object):
    '''
    Minimal text stream that writes whatever is printed into a log file
    (the compiled program's output was redirected to the step report).
    '''
    def __init__(self, path):
        self._f = io.open(path, 'w', encoding='utf-8')

    def write(self, s):
        if isinstance(s, bytes):
            s = s.decode('utf-8', 'replace')
        self._f.write(s)

    def flush(self):
        self._f.flush()

    def close(self):
        self._f.close()


def run_ustar_cp(input_dir, output_dir, log_file=None, nboot=100, seed=None):
    '''
    Runs the CP ustar threshold estimation on all the *_qca_ustar_*.csv files
    in a directory, writing <site>_uscp_<year>.txt files into output_dir.

    :param input_dir: directory with the *_qca_ustar_*.csv input files
    :type input_dir: str
    :param output_dir: directory for the output files (created if missing)
    :type output_dir: str
    :param log_file: if given, what the program prints is written to this file
    :type log_file: str
    :param nboot: number of bootstrap replicas (100 in ONEFlux)
    :type nboot: int
    :param seed: None for MATLAB's default random state (reproduces the
                 original program); integer N is equivalent to rng(N)
    :type seed: int
    :return: 0 if all the files were processed, 1 if any failed (e.g. not
             enough valid night data or too few significant change points)
    :rtype: int
    '''
    if log_file is None:
        return _launch(input_dir, output_dir, nBoot=nboot, seed=seed)
    stream = _LogStream(log_file)
    saved = sys.stdout
    sys.stdout = stream
    try:
        return _launch(input_dir, output_dir, nBoot=nboot, seed=seed)
    finally:
        sys.stdout = saved
        stream.close()
