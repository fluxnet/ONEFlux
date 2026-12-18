"""launch.m -- command line driver of the ustar_cp program.

    python -m oneflux_steps.ustar_cp.launch [input_folder [output_folder]] [--seed N] [--nboot N]

For each <input_folder>/*_qca_ustar_*.csv computes the annual u* threshold
with the 4-season change-point bootstrap and writes
<output_folder>/<site>_uscp_<year>.txt (one Cp per bootstrap, then the
processing notes).  Exit code 1 if any file could not be processed.
"""
from __future__ import division, print_function

import argparse
import fnmatch
import io
import os
import sys
import time

import numpy as np

from .cpdAssignUStarTh20100901 import cpdAssignUStarTh20100901
from .cpdBootstrapUStarTh4Season20100901 import cpdBootstrapUStarTh4Season20100901

INPUT_COLUMNS = ['USTAR', 'NEE', 'TA', 'PPFD_IN', 'SW_IN']
USTAR_INDEX, NEE_INDEX, TA_INDEX, PPFD_INDEX, RG_INDEX = range(5)

_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
           'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def _datestr_now():
    """datestr(clock): dd-mmm-yyyy HH:MM:SS"""
    tm = time.localtime()
    return '%02d-%s-%04d %02d:%02d:%02d' % (
        tm.tm_mday, _MONTHS[tm.tm_mon - 1], tm.tm_year,
        tm.tm_hour, tm.tm_min, tm.tm_sec)


def _num(s):
    try:
        return float(s)
    except ValueError:
        return np.nan


class _InputError(Exception):
    pass


_FAIL = (False,) + (None,) * 8
_SKIP = (None,) + (None,) * 8


def _read_header(lines):
    """Parse the keyword lines; returns (site, year, notes, header_index).

    notes is in MATLAB order (last note first), as written back to the output.
    """
    def field(i, key, label=None):
        if i >= len(lines) or not lines[i][:len(key)].lower() == key.lower():
            raise _InputError('%s keyword not found.' % (label or key.lower()))
        # strrep removes every occurrence of '<key>,' in the line (sic)
        return lines[i].replace(key + ',', '')

    site = field(0, 'site')
    year = field(1, 'year')
    field(2, 'lat')
    field(3, 'lon')
    field(4, 'timezone')
    field(5, 'htower')
    field(6, 'timeres')
    field(7, 'Sc_negl', 'sc_negl')
    notes = [field(8, 'notes')]
    i = 9
    while i < len(lines) and lines[i][:5].lower() == 'notes':
        notes.insert(0, lines[i].replace('notes,', ''))
        i += 1
    return site, year, notes, 8 + len(notes)


def load_input(path):
    """Reads one *_qca_ustar_*.csv and prepares the arrays used by the program.

    Returns (ok, site, year, notes, t, NEE, uStar, T, fNight).  ok is True,
    False (the input is not valid: the reason is printed) or None (skipped
    because NEE/uStar are empty); the other items are None unless ok is True.
    """
    with io.open(path, 'r', encoding='latin-1') as fid:
        lines = [ln.rstrip('\r\n') for ln in fid if ln.strip() != '']

    try:
        site, year, notes, ihead = _read_header(lines)
    except _InputError as e:
        print(str(e))
        return _FAIL

    header = [h.strip() for h in lines[ihead].split(',')]
    columns_index = [-1] * len(INPUT_COLUMNS)
    for y, h in enumerate(header):
        for i, cname in enumerate(INPUT_COLUMNS):
            if h.lower() == cname.lower() or h.lower() == ('itp' + cname).lower():
                if columns_index[i] != -1:
                    print('column %s already founded at index %d' % (cname, i + 1))
                    return _FAIL
                columns_index[i] = y

    ppfd_from_rg = False
    on_error = False
    for i, ci in enumerate(columns_index):
        if ci == -1:
            if i == PPFD_INDEX:
                ppfd_from_rg = True
            else:
                print('column %s not found!' % INPUT_COLUMNS[i])
                on_error = True
    if on_error:
        return _FAIL

    use = [ci for ci in columns_index if ci != -1]
    rows = []
    for ln in lines[ihead + 1:]:
        parts = ln.split(',')
        rows.append([_num(parts[c]) if c < len(parts) else np.nan for c in use])
    data = np.array(rows, dtype=float).reshape(len(rows), len(use))
    col = dict(zip([i for i, ci in enumerate(columns_index) if ci != -1],
                   range(len(use))))

    uStar = data[:, col[USTAR_INDEX]].copy()
    NEE = data[:, col[NEE_INDEX]].copy()
    Ta = data[:, col[TA_INDEX]].copy()
    Rg = data[:, col[RG_INDEX]].copy()
    if not ppfd_from_rg:
        PPFD = data[:, col[PPFD_INDEX]].copy()
        with np.errstate(invalid='ignore'):
            if np.sum(PPFD < -9990) == PPFD.size:
                ppfd_from_rg = True
    if ppfd_from_rg:
        print('(PPFD_IN from SW_IN)...', end='')
        PPFD = Rg * 2.24
        with np.errstate(invalid='ignore'):
            PPFD[Rg < -9990] = -9999

    for a in (uStar, NEE, Ta, PPFD, Rg):
        a[a == -9999] = np.nan

    if np.isnan(NEE).all():
        print('NEE is empty!')
        return _SKIP
    if np.isnan(uStar).all():
        print('uStar is empty!')
        return _SKIP
    if Ta.size == 0:
        print('Ta is empty!')
        return _SKIP
    if Rg.size == 0:
        print('Rg is empty!')
        return _SKIP

    # insert Dtime (sic: the MATLAB code derives the number of records per
    # day from the length of the series, and starts at day 1 + 1/nrPerDay)
    N = len(uStar)
    nrPerDay = N % 365
    if nrPerDay == 0:
        nrPerDay = N % 364
    steps = np.full(N, 1.0 / nrPerDay)
    steps[0] = 1 + 1.0 / nrPerDay
    t = np.cumsum(steps)

    with np.errstate(invalid='ignore'):
        fNight = Rg < 5      # flag nighttime periods
    T = Ta
    return True, site, year, notes, t, NEE, uStar, T, fNight


def process_file(path, name, output_folder, nBoot, seed):
    """Processes one input file; returns (ok, error_message_or_None, Cp).

    ok is True (output written), False (failure) or None (skipped because
    NEE/uStar are empty); Cp is the vector of bootstrap thresholds or None.
    """
    ok, site, year, notes, t, NEE, uStar, T, fNight = load_input(path)
    if ok is not True:
        return ok, None, None

    cSiteYr = os.path.basename(name).replace('.txt', '').replace('_ut', '_barr')

    # seed: integer (or None) for a fresh generator, or a RandomState shared
    # with other files (see launch())
    rng = seed if isinstance(seed, np.random.RandomState) else np.random.RandomState(seed)
    Cp2, Stats2, Cp3, Stats3 = cpdBootstrapUStarTh4Season20100901(
        t, NEE, uStar, T, fNight, cSiteYr, nBoot, rng)

    res = cpdAssignUStarTh20100901(Stats2, cSiteYr)
    Cp, cFailure = res[0], res[5]

    if not cFailure:
        outname = os.path.join(output_folder, '%s_uscp_%s.txt' % (site, year))
        with io.open(outname, 'wb') as fo:
            body = ''.join('%.8g\n' % v if not np.isnan(v) else 'NaN\n' for v in Cp)
            fo.write(body.encode('latin-1'))
            fo.write(('\n;processed with ustar_mp 1.0 on %s\n' % _datestr_now())
                     .encode('latin-1'))
            for note in reversed(notes):
                fo.write((';%s\n' % note).encode('latin-1', 'replace'))
        print('ok')
        return True, None, Cp
    print(cFailure)
    return False, '%s_uscp_%s %s' % (site, year, cFailure), None


# MATLAB's default random state when a program starts (rng('default')): the
# Mersenne Twister seeded with 5489.  The compiled ustar_cp always started
# from it and processed all the years of a site in one run, so using the same
# generator in the same order reproduces its results exactly.
DEFAULT_SEED = 5489


def launch(input_folder=None, output_folder=None, nBoot=100, seed=None):
    """Processes every *_qca_ustar_*.csv of input_folder, in file-name order.

    All the files share one random generator, as in the MATLAB program:
    seed None starts from MATLAB's default state (5489), which reproduces the
    original compiled program; an integer N is equivalent to rng(N) before
    running launch.m.  Returns 0, or 1 if any file could not be processed.
    """
    exitcode = 0
    input_folder = input_folder or os.getcwd()
    output_folder = output_folder or os.getcwd()
    if not os.path.isdir(output_folder):
        os.makedirs(output_folder)
    rng = np.random.RandomState(DEFAULT_SEED if seed is None else seed)

    print('\n\nUstar Threshold Computation by Alan Barr\n\ninput in %s\noutput in %s\n'
          % (input_folder, output_folder))
    names = sorted(f for f in os.listdir(input_folder)
                   if fnmatch.fnmatch(f, '*_qca_ustar_*.csv'))
    error_str = []
    print('%d files founded.\n' % len(names))

    for n, name in enumerate(names, 1):
        print('processing n.%02d, %s...' % (n, name), end='')
        sys.stdout.flush()
        try:
            ok, err, _ = process_file(os.path.join(input_folder, name), name,
                                      output_folder, nBoot, rng)
        except IOError:
            print('unable to open file')
            exitcode = 1
            continue
        except Exception as e:     # one bad file must not stop the other years
            print('error: %s: %s' % (type(e).__name__, e))
            exitcode = 1
            continue
        if ok is False:
            exitcode = 1
        if err:
            error_str.append(err)
    return exitcode


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('input_folder', nargs='?', default=None)
    ap.add_argument('output_folder', nargs='?', default=None)
    ap.add_argument('--nboot', type=int, default=100, help='bootstrap replicas')
    ap.add_argument('--seed', type=int, default=None,
                    help='random seed (default: MATLAB default state, 5489)')
    a = ap.parse_args(argv)
    return launch(a.input_folder, a.output_folder, a.nboot, a.seed)


if __name__ == '__main__':
    sys.exit(main())
