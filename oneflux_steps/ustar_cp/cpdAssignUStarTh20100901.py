"""cpdAssignUStarTh20100901.m

Aggregates and assigns uStarTh from the Stats* records produced by
cpdBootstrapUStarTh4Season20100901 (Stats2: operational 2-parameter model).

    (CpA, nA, tW, CpW, cMode, cFailure, fSelect, sSine,
     FracSig, FracModeD, FracSelect) = cpdAssignUStarTh20100901(Stats, cSiteYr)

Stats is a dict of arrays, 2D (nWindows x nBoot) or 3D
(nWindows x nStrata x nBoot).  CpA is the vector (nBoot) of annual uStarTh
means.  Only significant (p <= 0.05) change points in the dominant mode
(Deficit b1>0 / Excess b1<0), after outlier exclusion, are used; no
assignment is made (cFailure set, CpA NaN) if the detection failure rate is
too high.  The plotting branch (fPlot) is not translated.

Faithful to the MATLAB code, including a quirk in the outlier test: every
column is normalised using x(:,1) (the Cp column) instead of its own column.
"""
from __future__ import division, print_function

import warnings

import numpy as np

from .fc_helpers import (fcBin, fcEqnAnnualSine, fcNaniqr, fcr2Calc,
                         fcx2colvec)
from .matlab_compat import colon, nanmean, nanmedian, prctile


def _ratio(a, b):
    return float(a) / float(b) if b != 0 else np.nan


def cpdAssignUStarTh20100901(Stats, cSiteYr=''):
    CpA = None
    nA = None
    tW = None
    CpW = None
    fSelect = None
    cMode = ''
    cFailure = ''
    sSine = None
    FracSig = None
    FracModeD = None
    FracSelect = None

    def out():
        return (CpA, nA, tW, CpW, cMode, cFailure, fSelect, sSine,
                FracSig, FracModeD, FracSelect)

    nDim = Stats['Cp'].ndim
    if nDim == 2:
        nWindows, nBoot = Stats['Cp'].shape
        nStrata = 1
        nStrataN = 0.5
    elif nDim == 3:
        nWindows, nStrata, nBoot = Stats['Cp'].shape
        nStrataN = 1
    else:
        cFailure = 'Stats must be 2D or 3D.'
        return out()
    nWindowsN = 4
    nSelectN = nWindowsN * nStrataN * nBoot

    CpA = np.full(nBoot, np.nan)
    nA = np.full(nBoot, np.nan)
    tW = np.full(nWindows, np.nan)
    CpW = np.full(nWindows, np.nan)

    with np.errstate(all='ignore'), warnings.catch_warnings():
        warnings.simplefilter('ignore')

        # extract variable arrays; xmt and xCp keep the array shape
        xmt = Stats['mt']
        xCp = Stats['Cp']
        mt = fcx2colvec(Stats['mt'])
        Cp = fcx2colvec(Stats['Cp'])
        b1 = fcx2colvec(Stats['b1'])
        c2 = fcx2colvec(Stats['c2'])
        cib1 = fcx2colvec(Stats['cib1'])
        cic2 = fcx2colvec(Stats['cic2'])
        p = fcx2colvec(Stats['p'])
        pSig = 0.05
        fP = p <= pSig

        # operational 2-parameter or diagnostic 3-parameter model?
        nPar = 3
        if np.sum(~np.isnan(c2)) == 0:
            nPar = 2
            c2 = 0 * b1
            cic2 = c2.copy()

        # classify Cp regressions by the slopes b1 and c2:
        # ModeE: atypical significant Cp (b1<c2); ModeD: typical (b1>=c2)
        iTry = np.where(~np.isnan(mt))[0]
        nTry = len(iTry)
        valid = ~np.isnan(b1 + c2 + Cp)
        iSig = np.where(fP & valid)[0]
        nSig = len(iSig)
        iModeE = np.where(fP & (b1 < c2))[0]
        nModeE = len(iModeE)
        iModeD = np.where(fP & (b1 >= c2))[0]
        nModeD = len(iModeD)

        # evaluate and accept the primary mode of significant Cps
        if nModeD >= nModeE:
            iSelect = iModeD
            cMode = 'D'
        else:
            iSelect = iModeE
            cMode = 'E'
        nSelect = len(iSelect)
        fSelect = np.zeros(fP.shape, dtype=bool)
        fSelect[iSelect] = True
        fModeD = np.full(fP.shape, np.nan)
        fModeD[iModeD] = 1
        fModeE = np.full(fP.shape, np.nan)
        fModeE[iModeE] = 1

        FracSig = _ratio(nSig, nTry)
        FracModeD = _ratio(nModeD, nSig)
        FracSelect = _ratio(nSelect, nTry)

        # abort if too few of the regressions produce significant Cps
        if FracSelect < 0.10:
            cFailure = 'Less than 10% successful detections. '
            return out()

        # exclude outliers from the selected mode based on Cp and regression
        # stats
        if nPar == 2:
            x = np.column_stack((Cp, b1, cib1))
        else:
            x = np.column_stack((Cp, b1, c2, cib1, cic2))
        nx = x.shape[1]

        mx = nanmedian(x, axis=0)
        sx = fcNaniqr(x)
        xNorm = np.full(x.shape, np.nan)
        for i in range(nx):
            xNorm[:, i] = (x[:, 0] - mx[i]) / sx[i]   # (sic) x(:,1) for all i
        allnan = np.all(np.isnan(xNorm), axis=1)
        xNormX = np.where(allnan, np.nan,
                          np.nanmax(np.where(np.isnan(xNorm), -np.inf,
                                             np.abs(xNorm)), axis=1))
        ns = 5
        fOut = xNormX > ns
        iOut = np.where(fOut)[0]
        iSelect = np.setdiff1d(iSelect, iOut)
        nSelect = len(iSelect)
        fSelect = ~fOut & fSelect
        fModeD[iOut] = np.nan
        iModeD = np.where(fModeD == 1)[0]
        nModeD = len(iModeD)
        fModeE[iOut] = np.nan
        iModeE = np.where(fModeE == 1)[0]
        nModeE = len(iModeE)
        iSig = np.union1d(iModeD, iModeE)
        nSig = len(iSig)

        FracSig = _ratio(nSig, nTry)
        FracModeD = _ratio(nModeD, nSig)
        FracSelect = _ratio(nSelect, nTry)

        if nSelect < nSelectN:
            cFailure = 'Too few selected change points: %g/%g' % (nSelect, nSelectN)
            return out()

        # aggregate the values to season and year
        xCpSelect = np.full(Cp.shape, np.nan)
        xCpSelect[iSelect] = Cp[iSelect]
        if nDim == 2:
            CpA = fcx2colvec(nanmean(xCpSelect.reshape((nWindows, nBoot), order='F'), axis=0))
            nA = fcx2colvec(np.sum(~np.isnan(xCpSelect.reshape((nWindows, nBoot), order='F')), axis=0))
        else:
            sel = xCpSelect.reshape((nWindows * nStrata, nBoot), order='F')
            CpA = fcx2colvec(nanmean(sel, axis=0))
            nA = fcx2colvec(np.sum(~np.isnan(sel), axis=0))

        # seasonal variation: mean tW and CpW for each window, selected data
        try:
            nW = nanmedian(np.sum(~np.isnan(
                xmt.reshape((nWindows, nStrata * nBoot), order='F')), axis=0))
            iS = np.argsort(mt[iSelect], kind='mergesort')
            mtSelect = mt[iSelect][iS]
            CpSelect = Cp[iSelect[iS]]
            xBins = prctile(mtSelect, colon(0.0, 100.0 / nW, 100.0))
            n, tW, CpW = fcBin(mtSelect, CpSelect, xBins, 0)
        except (ValueError, ZeroDivisionError):
            pass

        # fit an annual sine curve
        try:
            from scipy.optimize import curve_fit
            mts = mt[iSelect]
            Cps = Cp[iSelect]
            bSine, _ = curve_fit(lambda tt, b0, b1_, b2: fcEqnAnnualSine([b0, b1_, b2], tt),
                                 mts, Cps, p0=[1, 1, 1], method='lm')
            yHat = fcEqnAnnualSine(bSine, mts)
            r2 = fcr2Calc(Cps, yHat)
            if bSine[1] < 0:
                bSine[1] = -bSine[1]
                bSine[2] = bSine[2] + 365.25 / 2
            bSine[2] = np.mod(bSine[2], 365.25)
            sSine = np.concatenate((bSine, [r2]))
        except (RuntimeError, ValueError, TypeError):
            sSine = np.full(4, np.nan)

    return out()
