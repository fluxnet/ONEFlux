"""cpdEvaluateUStarTh4Season20100901.m

Estimates uStarTh for one site-year of data with change-point detection,
within the framework of Papale et al. (2006).  The year is stratified by
time (4 seasons, moving windows of fixed size) and temperature (4-8
classes), each stratum with a fixed number of data; the change point is
estimated independently for each stratum with the 2-parameter (operational)
and 3-parameter (diagnostic) models.

    Cp2, Stats2, Cp3, Stats3 = cpdEvaluateUStarTh4Season20100901(
        t, NEE, uStar, T, fNight, cSiteYr)

Cp2, Cp3 are (nSeasons x nStrataX) arrays.  The MATLAB array of structures
Stats2/Stats3 is returned as a dict of arrays: Stats2['Cp'][iSeason, iStrata],
etc. (same shape as Cp2).  The plotting branch (fPlot) is not translated.
"""
from __future__ import division, print_function

import numpy as np

from .cpdFindChangePoint20100901 import CP_FIELDS, cpdFindChangePoint20100901
from .fc_helpers import fcBin, fcDatevec, fcDoy
from .matlab_compat import (colon, corrcoef_p, datenum, matlab_mean, nanmedian, prctile,
                            round_half_away)

STATS_FIELDS = CP_FIELDS + ['mt', 'ti', 'tf', 'ruStarVsT', 'puStarVsT',
                            'mT', 'ciT']


def newStats(shape):
    """Structured record 'StatsMT' replicated over an array of given shape."""
    return dict((k, np.full(shape, np.nan)) for k in STATS_FIELDS)


def cpdEvaluateUStarTh4Season20100901(t, NEE, uStar, T, fNight, cSiteYr=''):
    t = np.array(t, dtype=float)
    NEE = np.array(NEE, dtype=float)
    uStar = np.array(uStar, dtype=float)
    T = np.array(T, dtype=float)
    fNight = np.array(fNight, dtype=bool)

    nt = len(t)
    y, m, d = fcDatevec(t)[:3]
    iYr = np.median(y)
    EndDOY = float(fcDoy(datenum(iYr, 12, 31.5)))

    nPerDay = int(round_half_away(1.0 / nanmedian(np.diff(t))))

    nSeasons = 4
    nStrataN = 4
    nStrataX = 8
    nBins = 50
    nPerBin = 5
    if nPerDay == 24:
        nPerBin = 3
    elif nPerDay == 48:
        nPerBin = 5
    nPerSeasonN = nStrataN * nBins * nPerBin
    nN = nSeasons * nPerSeasonN

    with np.errstate(invalid='ignore'):
        uStar[(uStar < 0) | (uStar > 3)] = np.nan  # reduced to 3 on 15 Jan 2010

    def annual():
        return np.where(fNight & ~np.isnan(NEE + uStar + T))[0]

    itAnnual = annual()
    ntAnnual = len(itAnnual)

    Cp2 = np.full((nSeasons, nStrataX), np.nan)
    Cp3 = np.full((nSeasons, nStrataX), np.nan)
    Stats2 = newStats((nSeasons, nStrataX))
    Stats3 = newStats((nSeasons, nStrataX))

    if ntAnnual < nN:
        return Cp2, Stats2, Cp3, Stats3

    nPerSeason = int(round_half_away(ntAnnual / nSeasons))

    # move December to the beginning of the year and date it as previous year
    itD = np.where(m == 12)[0]
    itReOrder = np.concatenate((np.arange(itD.min(), nt), np.arange(0, itD.min())))
    t[itD] = t[itD] - EndDOY
    t = t[itReOrder]
    T = T[itReOrder]
    uStar = uStar[itReOrder]
    NEE = NEE[itReOrder]
    fNight = fNight[itReOrder]

    itAnnual = annual()
    ntAnnual = len(itAnnual)

    # reset nPerSeason based on the actual number of good data;
    # nSeasons is a temporary variable
    nSeasons = int(round_half_away(ntAnnual / nPerSeason))
    nPerSeason = ntAnnual / nSeasons
    nPerSeason = int(round_half_away(nPerSeason))

    # stratify in two dimensions: time (moving windows) and temperature class
    for iSeason in range(1, nSeasons + 1):

        if iSeason == 1:
            jtSeason = np.arange(0, nPerSeason)
        elif iSeason == nSeasons:
            jtSeason = np.arange((nSeasons - 1) * nPerSeason, ntAnnual)
        else:
            jtSeason = np.arange((iSeason - 1) * nPerSeason, iSeason * nPerSeason)
        itSeason = itAnnual[jtSeason]
        ntSeason = len(itSeason)
        nStrata = ntSeason // (nBins * nPerBin)
        if nStrata < nStrataN:
            nStrata = nStrataN
        if nStrata > nStrataX:
            nStrata = nStrataX

        TTh = prctile(T[itSeason], colon(0.0, 100.0 / nStrata, 100.0))
        for iStrata in range(1, nStrata + 1):

            itStrata = np.where((T >= TTh[iStrata - 1]) & (T <= TTh[iStrata]))[0]
            itStrata = np.intersect1d(itStrata, itSeason)

            n, muStar, mNEE = fcBin(uStar[itStrata], NEE[itStrata], None, nPerBin)

            xCp2, xs2, xCp3, xs3 = cpdFindChangePoint20100901(muStar, mNEE)

            # add fields not assigned by cpdFindChangePoint
            n, muStar, mT = fcBin(uStar[itStrata], T[itStrata], None, nPerBin)
            r, p = corrcoef_p(muStar, mT)

            if len(itStrata):
                xs2['mt'] = matlab_mean(t[itStrata])
                xs2['ti'] = t[itStrata[0]]
                xs2['tf'] = t[itStrata[-1]]
                xs2['mT'] = matlab_mean(T[itStrata])
                pc = prctile(T[itStrata], [2.5, 97.5])
                xs2['ciT'] = 0.5 * (pc[1] - pc[0])
            xs2['ruStarVsT'] = r
            xs2['puStarVsT'] = p

            for k in ('mt', 'ti', 'tf', 'ruStarVsT', 'puStarVsT', 'mT', 'ciT'):
                xs3[k] = xs2[k]

            i, j = iSeason - 1, iStrata - 1
            Cp2[i, j] = xCp2
            Cp3[i, j] = xCp3
            for k in xs2:
                Stats2[k][i, j] = xs2[k]
            for k in xs3:
                Stats3[k][i, j] = xs3[k]

    return Cp2, Stats2, Cp3, Stats3
