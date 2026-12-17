"""Helper functions (fc*.m / mydatevec.m) of the MATLAB ustar_cp program.

fcBin             <- fcBin.m   (the function inside is named cpdBin)
fcDatevec         <- fcDatevec.m / mydatevec.m
fcDoy             <- fcDoy.m
fcNaniqr          <- fcNaniqr.m
fcEqnAnnualSine   <- fcEqnAnnualSine.m
fcr2Calc          <- fcr2Calc.m
fcx2colvec/rowvec <- fcx2colvec.m / fcx2rowvec.m

Plot helpers (fcDatetick, fcFigLoc) are not translated: no plotting.
"""
from __future__ import division, print_function

import numpy as np

from .matlab_compat import colon, datenum, datevec, matlab_mean, prctile


def _binmeans(x, y, xL, xU, nPerBin):
    """Means of x and y over the bins xL(i) <= x <= xU(i) (both borders
    inclusive) that hold at least nPerBin points; x, y without NaNs."""
    order = np.argsort(x, kind='mergesort')
    xs = x[order]
    lo = np.searchsorted(xs, xL, side='left')
    hi = np.searchsorted(xs, xU, side='right')
    mx, my = [], []
    for a, b in zip(lo, hi):
        if b - a >= nPerBin:
            # members in their original order, so that the sums are
            # accumulated in the same order as MATLAB's mean(x(ix))
            ix = np.sort(order[a:b])
            mx.append(matlab_mean(x[ix]))
            my.append(matlab_mean(y[ix]))
    return np.array(mx), np.array(my)


def fcBin(x, y, dx, nPerBin):
    """[nBins, mx, my] = fcBin(x, y, dx, nPerBin)

    Binned means of x and y.  dx is None/empty (bins of nPerBin points
    delimited by percentiles of x), a positive scalar (bin width) or a vector
    (bin borders).  Both borders are inclusive, as in the MATLAB code.
    """
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    nBins = 0
    mx = np.empty(0)
    my = np.empty(0)

    if dx is None or np.size(dx) == 0:
        # dx empty: use nPerBin to bin the data into bins of nPerBin points
        good = ~np.isnan(x + y)
        nYaN = int(good.sum())
        nBins = nYaN // int(nPerBin)
        mx = np.full(nBins, np.nan)
        my = np.full(nBins, np.nan)
        if nBins == 0:
            return nBins, mx, my
        iprctile = colon(0.0, 100.0 / nBins, 100.0)
        edges = prctile(x[good], iprctile)
        kx, ky = _binmeans(x[good], y[good], edges[:-1], edges[1:], nPerBin)
        mx[:len(kx)] = kx
        my[:len(ky)] = ky
        return nBins, mx, my

    dx = np.asarray(dx, dtype=float).ravel()
    if dx.size == 1:
        # dx is a scalar binning interval
        if dx[0] <= 0:
            print('Function cpdBin aborted. dx cannot be <=0. ')
            return 0, mx, my
        d = dx[0]
        lo = np.floor(np.nanmin(x) / d) * d
        hi = np.ceil(np.nanmax(x) / d) * d
        mxl, myl = [], []
        for jx in colon(lo, d, hi):
            ix = ~np.isnan(x + y) & (np.abs(x - jx) < 0.5 * d)
            if ix.sum() >= nPerBin:
                mxl.append(matlab_mean(x[ix]))
                myl.append(matlab_mean(y[ix]))
        return len(mxl), np.array(mxl), np.array(myl)

    # dx is a vector of bin borders
    if np.all(dx <= 0):
        print('Function cpdBin aborted. dx cannot be <=0. ')
        return 0, mx, my
    good = ~np.isnan(x + y)
    mxl, myl = _binmeans(x[good], y[good], dx[:-1], dx[1:], nPerBin)
    return len(mxl), mxl, myl


def fcDatevec(t):
    """[y,m,d,h,mn,s] = fcDatevec(t): like datevec, but 0000 UTC is returned
    as 2400 UTC of the previous day."""
    t = np.asarray(t, dtype=float)
    shape = t.shape
    t = t.ravel()
    good = ~np.isnan(t)
    y, m, d, h, mn, s = [np.full(t.shape, np.nan) for _ in range(6)]
    yy, mm, dd, hh, mmn, ss = datevec(t[good])
    y[good], m[good], d[good] = yy, mm, dd
    h[good], mn[good], s[good] = hh, mmn, ss

    i2400 = np.where((h == 0) & (mn == 0) & (s == 0))[0]
    if i2400.size:
        y2, m2, d2 = datevec(t[i2400] - 1)[:3]
        y[i2400], m[i2400], d[i2400] = y2, m2, d2
        h[i2400] = 24
    return [a.reshape(shape) for a in (y, m, d, h, mn, s)]


def fcDoy(t):
    """Day of year; the 2400 period belongs to the day it ends."""
    y, m, d = fcDatevec(t)[:3]
    tt = datenum(y, m, d)
    return np.floor(tt - datenum(y - 1, 12, 31))


def fcNaniqr(X):
    """Interquartile range ignoring NaNs: scalar for a vector, one value per
    column for a 2D matrix (NaN for columns with <=3 valid values).

    Quirk kept from the MATLAB code: for a vector the IQR is only computed
    when it has <=3 valid values (the condition is inverted w.r.t. the 2D
    case).
    """
    X = np.asarray(X, dtype=float)
    if X.ndim == 1 or min(X.shape) == 1:
        v = X.ravel()
        v = v[~np.isnan(v)]
        iqr = np.nan
        if v.size <= 3:
            p = prctile(v, [25, 75])
            iqr = p[1] - p[0]
        return iqr
    nc = X.shape[1]
    iqr = np.full(nc, np.nan)
    for ic in range(nc):
        v = X[:, ic]
        v = v[~np.isnan(v)]
        if v.size > 3:
            p = prctile(v, [25, 75])
            iqr[ic] = p[1] - p[0]
    return iqr


def fcEqnAnnualSine(b, t):
    nDaysPerYr = float(datenum(2000 - 1, 12, 31)) / 2000
    Omega = 2 * np.pi / nDaysPerYr
    return b[0] + b[1] * np.sin(Omega * (np.asarray(t, dtype=float) - b[2]))


def fcr2Calc(y, yHat):
    y = np.asarray(y, dtype=float)
    yHat = np.asarray(yHat, dtype=float)
    ym = matlab_mean(y)
    SSreg = np.sum((yHat - ym) ** 2)
    SStotal = np.sum((y - ym) ** 2)
    return SSreg / SStotal


def fcx2colvec(x):
    """Column vector, MATLAB (column-major) element order."""
    return np.asarray(x).reshape(-1, order='F')


def fcx2rowvec(x):
    return np.asarray(x).reshape(-1, order='F')
