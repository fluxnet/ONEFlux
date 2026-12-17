"""cpdBootstrapUStarTh4Season20100901.m

Bootstrap of the 4-season uStarTh evaluation (Barr's implementation of the
Lund and Reeves (2002) / Wang (2003) change-point detection).

    Cp2, Stats2, Cp3, Stats3 = cpdBootstrapUStarTh4Season20100901(
        t, NEE, uStar, T, fNight, cSiteYr, nBoot, rng=None)

Cp2, Cp3 are (nSeasons x nStrataX x nBoot) arrays; Stats2, Stats3 are dicts
of arrays of the same shape (the MATLAB array of structures).

rng: numpy RandomState (or an integer seed, or None) replacing MATLAB's
randi().  With integer seed s the draws are identical to MATLAB's after
rng(s,'twister'), so the whole procedure can be reproduced exactly; with
other seeds (or None) the results match MATLAB's only statistically.
"""
from __future__ import division, print_function

import numpy as np

from .cpdEvaluateUStarTh4Season20100901 import (
    cpdEvaluateUStarTh4Season20100901, newStats)
from .matlab_compat import nanmedian, round_half_away


def cpdBootstrapUStarTh4Season20100901(t, NEE, uStar, T, fNight, cSiteYr,
                                       nBoot, rng=None, indices=None):
    """indices: optional (nt x nBoot) array of 0-based bootstrap indices (each
    column already sorted) used instead of random draws, to reproduce a run
    made with known random numbers (see matlab_check/det_full.m)."""
    if not isinstance(rng, np.random.RandomState):
        rng = np.random.RandomState(rng)

    t = np.asarray(t, dtype=float)
    NEE = np.asarray(NEE, dtype=float)
    uStar = np.array(uStar, dtype=float)
    T = np.asarray(T, dtype=float)
    fNight = np.asarray(fNight, dtype=bool)

    nt = len(t)
    nPerDay = int(round_half_away(1.0 / nanmedian(np.diff(t))))

    iNight = np.where(fNight)[0]
    with np.errstate(invalid='ignore'):
        uStar[(uStar < 0) | (uStar > 4)] = np.nan

    nSeasons = 4
    nStrataN = 4
    nStrataX = 8
    nBins = 50
    nPerBin = 5
    if nPerDay == 24:
        nPerBin = 3
    elif nPerDay == 48:
        nPerBin = 5
    nPerSeason = nStrataN * nBins * nPerBin
    ntN = nSeasons * nPerSeason

    itNee = np.where(~np.isnan(NEE + uStar + T))[0]
    itNee = np.intersect1d(itNee, iNight)
    ntNee = len(itNee)

    Cp2 = np.full((nSeasons, nStrataX, nBoot), np.nan)
    Cp3 = np.full((nSeasons, nStrataX, nBoot), np.nan)
    Stats2 = newStats((nSeasons, nStrataX, nBoot))
    Stats3 = newStats((nSeasons, nStrataX, nBoot))

    if ntNee >= ntN:
        for iBoot in range(nBoot):
            if indices is None:
                # MATLAB: it=sort(randi(nt,nt,1)).  randi draws floor(nt*rand)+1
                # from the Mersenne Twister, which is also numpy's generator:
                # with the same seed this reproduces rng(seed,'twister')
                # exactly (checked for 49 site-years x 100 replicas)
                it = np.sort(np.floor(rng.random_sample(nt) * nt).astype(int))
            else:
                it = np.asarray(indices[:, iBoot], dtype=int)

            xCp2, xStats2, xCp3, xStats3 = cpdEvaluateUStarTh4Season20100901(
                t[it], NEE[it], uStar[it], T[it], fNight[it], cSiteYr)

            Cp2[:, :, iBoot] = xCp2
            Cp3[:, :, iBoot] = xCp3
            for k in xStats2:
                Stats2[k][:, :, iBoot] = xStats2[k]
                Stats3[k][:, :, iBoot] = xStats3[k]

    return Cp2, Stats2, Cp3, Stats3
