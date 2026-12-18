"""cpdFindChangePoint20100901.m

Operational version of the Lund and Reeves (2002) change-point detection
algorithm as modified and implemented by Alan Barr for uStarTh evaluation.

    Cp2, s2, Cp3, s3 = cpdFindChangePoint20100901(xx, yy)

- Cp2: change point (uStarTh) from the operational 2-parameter model,
- Cp3: change point from the diagnostic 3-parameter model,
- s2, s3: dicts with the statistics of the two evaluations,
- xx, yy: variables for change-point detection (uStar and NEE).

Cp2 and Cp3 are NaN if not significant.  The MATLAB header says s2.Cp/s3.Cp
retain the value anyway, but the code assigns Cp2/Cp3 (NaN when not
significant) to them, and so does this translation.
The plotting branch (fPlot) of the original is not translated.
"""
from __future__ import division, print_function

import numpy as np

from .cpdFmax2p import cpdFmax2pCp2, cpdFmax2pCp3
from .matlab_compat import lstsq, matlab_max, matlab_mean, regress

CP_FIELDS = ['n', 'Cp', 'Fmax', 'p', 'b0', 'b1', 'b2', 'c2',
             'cib0', 'cib1', 'cic2']


def _new_s():
    return dict((k, np.nan) for k in CP_FIELDS)


def _Fscores_loop(x, y, SSERed2, SSERed3):
    """Literal translation of the MATLAB loop: F score of the 2- and
    3-parameter models for each candidate change point x(i), i=1..n-1.
    Slow; kept as the reference for _Fscores (see the tests)."""
    n = len(x)
    nFull2 = 2
    nFull3 = 3
    Fc2 = np.full(n, np.nan)
    Fc3 = np.full(n, np.nan)
    ones = np.ones(n)
    with np.errstate(all='ignore'):
        for i in range(n - 1):
            # operational 2-parameter model: zero slope above Cp2
            x1 = x.copy()
            x1[i + 1:] = x[i]
            a2 = lstsq(np.column_stack((ones, x1)), y)
            yHat2 = a2[0] + a2[1] * x1
            SSEFull2 = np.sum((y - yHat2) ** 2)
            Fc2[i] = (SSERed2 - SSEFull2) / (SSEFull2 / (n - nFull2))

            # diagnostic 3-parameter model: non-zero slope above Cp3
            zAbv = np.zeros(n)
            zAbv[i + 1:] = 1
            x2 = (x - x[i]) * zAbv
            a3 = lstsq(np.column_stack((ones, x, x2)), y)
            yHat3 = a3[0] + a3[1] * x + a3[2] * x2
            SSEFull3 = np.sum((y - yHat3) ** 2)
            Fc3[i] = (SSERed3 - SSEFull3) / (SSEFull3 / (n - nFull3))
    return Fc2, Fc3


def _Fscores(x, y, SSERed2, SSERed3):
    """Same result as _Fscores_loop, with all the candidate change points
    fitted at once through the normal equations (x and y are centred first
    for conditioning; singular fits fall back to least squares)."""
    n = len(x)
    m = n - 1
    nFull2 = 2
    nFull3 = 3
    Fc2 = np.full(n, np.nan)
    Fc3 = np.full(n, np.nan)
    xc = x - x.mean()
    yc = y - y.mean()
    idx = np.arange(m)
    above = np.arange(n)[None, :] > idx[:, None]            # (m, n): j > i
    xi = xc[:m][:, None]

    with np.errstate(all='ignore'):
        # 2-parameter model: x1 = x, with x(i) above the change point
        X1 = np.where(above, xi, xc[None, :])
        Sx = X1.sum(axis=1)
        Sxx = (X1 ** 2).sum(axis=1)
        Sxy = X1.dot(yc)
        Sy = yc.sum()
        det = n * Sxx - Sx ** 2
        sing = ~(det > 1e-12 * n * Sxx)                     # x1 constant
        b1 = np.where(sing, 0.0, (n * Sxy - Sx * Sy) / det)
        b0 = (Sy - b1 * Sx) / n
        res = yc[None, :] - b0[:, None] - b1[:, None] * X1
        SSEFull2 = (res ** 2).sum(axis=1)
        Fc2[:m] = (SSERed2 - SSEFull2) / (SSEFull2 / (n - nFull2))

        # 3-parameter model: [1, x, (x - x(i)) above the change point]
        X2 = np.where(above, xc[None, :] - xi, 0.0)
        G = np.empty((m, 3, 3))
        G[:, 0, 0] = n
        G[:, 0, 1] = G[:, 1, 0] = 0.0                      # xc has zero mean
        G[:, 1, 1] = (xc ** 2).sum()
        G[:, 0, 2] = G[:, 2, 0] = X2.sum(axis=1)
        G[:, 1, 2] = G[:, 2, 1] = X2.dot(xc)
        G[:, 2, 2] = (X2 ** 2).sum(axis=1)
        rhs = np.empty((m, 3))
        rhs[:, 0] = Sy
        rhs[:, 1] = xc.dot(yc)
        rhs[:, 2] = X2.dot(yc)
        dg = G[:, 0, 0] * G[:, 1, 1] * G[:, 2, 2]
        dt = np.linalg.det(G)
        sing3 = ~(dt > 1e-10 * dg)
        G[sing3] = np.eye(3)
        coef = np.linalg.solve(G, rhs[:, :, None])[:, :, 0]
        res = (yc[None, :] - coef[:, 0:1] - coef[:, 1:2] * xc[None, :]
               - coef[:, 2:3] * X2)
        SSEFull3 = (res ** 2).sum(axis=1)
        Fc3[:m] = (SSERed3 - SSEFull3) / (SSEFull3 / (n - nFull3))

        # singular fits: use least squares, as the MATLAB backslash does
        for i in np.where(sing3)[0]:
            zAbv = np.zeros(n)
            zAbv[i + 1:] = 1
            x2 = (x - x[i]) * zAbv
            a3 = lstsq(np.column_stack((np.ones(n), x, x2)), y)
            yHat3 = a3[0] + a3[1] * x + a3[2] * x2
            SSEFull3 = np.sum((y - yHat3) ** 2)
            Fc3[i] = (SSERed3 - SSEFull3) / (SSEFull3 / (n - nFull3))
    return Fc2, Fc3


def cpdFindChangePoint20100901(xx, yy):
    Cp2 = np.nan
    Cp3 = np.nan
    s2 = _new_s()
    s3 = _new_s()

    # exclude missing data
    x = np.asarray(xx, dtype=float).ravel().copy()
    y = np.asarray(yy, dtype=float).ravel().copy()
    iNaN = np.isnan(x + y)
    x = x[~iNaN]
    y = y[~iNaN]
    n = len(x)
    if n < 10:
        return Cp2, s2, Cp3, s3

    with np.errstate(all='ignore'):
        # exclude extreme lin reg outliers
        a = lstsq(np.column_stack((np.ones(n), x)), y)
        yHat = a[0] + a[1] * x
        dy = y - yHat
        mdy = matlab_mean(dy)
        sdy = dy.std(ddof=1)
        ns = 4
        keep = ~(np.abs(dy - mdy) > ns * sdy)
        x = x[keep]
        y = y[keep]

        n = len(x)
        if n < 10:
            return Cp2, s2, Cp3, s3

        # reduced (null hypothesis) models for the significance tests
        yHat2 = matlab_mean(y)
        SSERed2 = np.sum((y - yHat2) ** 2)
        a = lstsq(np.column_stack((np.ones(n), x)), y)
        yHat3 = a[0] + a[1] * x
        SSERed3 = np.sum((y - yHat3) ** 2)
        nFull2 = 2
        nFull3 = 3

        # F score (Fc2 and Fc3) for each data point in order to find Fmax
        ones = np.ones(n)

        nEndPtsN = 3
        nEndPts = int(np.floor(0.05 * n))
        if nEndPts < nEndPtsN:
            nEndPts = nEndPtsN

        Fc2, Fc3 = _Fscores(x, y, SSERed2, SSERed3)

        # assign change points from the Fc2 and Fc3 maxima
        pSig = 0.05

        Fmax2, iCp2 = matlab_max(Fc2)
        xCp2 = x[iCp2]
        p2 = cpdFmax2pCp2(Fmax2, n)
        Cp2 = xCp2
        if p2 > pSig:
            Cp2 = np.nan

        Fmax3, iCp3 = matlab_max(Fc3)
        xCp3 = x[iCp3]
        p3 = cpdFmax2pCp3(Fmax3, n)
        Cp3 = xCp3
        if p3 > pSig:
            Cp3 = np.nan

        # assign values to s2 and s3, but only if not too close to end points
        # (iCp is 1-based in the MATLAB conditions)
        s2['n'] = n
        s3['n'] = n

        if (iCp2 + 1) > nEndPts and (iCp2 + 1) < (n - nEndPts):
            x1 = x.copy()
            x1[iCp2 + 1:] = xCp2
            a2, a2int = regress(y, np.column_stack((ones, x1)))
            s2['Cp'] = Cp2
            s2['Fmax'] = Fmax2
            s2['p'] = p2
            s2['b0'] = a2[0]
            s2['b1'] = a2[1]
            s2['cib0'] = 0.5 * (a2int[0, 1] - a2int[0, 0])
            s2['cib1'] = 0.5 * (a2int[1, 1] - a2int[1, 0])

        if (iCp3 + 1) > nEndPts and (iCp3 + 1) < (n - nEndPts):
            zAbv = np.zeros(n)
            zAbv[iCp3 + 1:] = 1
            x2 = (x - xCp3) * zAbv
            a3, a3int = regress(y, np.column_stack((ones, x, x2)))
            s3['Cp'] = xCp3
            s3['Fmax'] = Fmax3
            s3['p'] = p3
            s3['b0'] = a3[0]
            s3['b1'] = a3[1]
            s3['b2'] = a3[2]
            s3['c2'] = a3[1] + a3[2]
            s3['cib0'] = 0.5 * (a3int[0, 1] - a3int[0, 0])
            s3['cib1'] = 0.5 * (a3int[1, 1] - a3int[1, 0])
            s3['cic2'] = 0.5 * (a3int[2, 1] - a3int[2, 0])

    return Cp2, s2, Cp3, s3
