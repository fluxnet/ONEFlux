"""cpdFmax2pCp2.m and cpdFmax2pCp3.m

Probability p that the 2-parameter (operational) / 3-parameter (diagnostic)
change-point model fit is significant, interpolated in tables of critical
Fmax values (Wang, 2003).  Outside the table the F distribution is used.
"""
from __future__ import division, print_function

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.stats import f as fdist

from .matlab_compat import interp1_pchip

_pTable2 = np.array([0.80, 0.90, 0.95, 0.99])
_nTable2 = np.array([10, 15, 20, 30, 50, 70, 100, 150, 200, 300, 500, 700, 1000],
                    dtype=float)
_FmaxTable2 = np.array([
    [3.9293, 6.2992, 9.1471, 18.2659],
    [3.7734, 5.6988, 7.8770, 13.8100],
    [3.7516, 5.5172, 7.4426, 12.6481],
    [3.7538, 5.3224, 7.0306, 11.4461],
    [3.7941, 5.3030, 6.8758, 10.6635],
    [3.8548, 5.3480, 6.8883, 10.5026],
    [3.9798, 5.4465, 6.9184, 10.4527],
    [4.0732, 5.5235, 6.9811, 10.3859],
    [4.1467, 5.6136, 7.0624, 10.5596],
    [4.2770, 5.7391, 7.2005, 10.6871],
    [4.4169, 5.8733, 7.3421, 10.6751],
    [4.5556, 6.0591, 7.5627, 11.0072],
    [4.7356, 6.2738, 7.7834, 11.2319]])

_pTable3 = np.array([0.90, 0.95, 0.99])
_nTable3 = np.array(list(range(10, 101, 10)) + list(range(150, 601, 50)) +
                    [800, 1000, 2500], dtype=float)
_FmaxTable3 = np.array([
    [11.646, 15.559, 28.412],
    [9.651, 11.948, 18.043],
    [9.379, 11.396, 16.249],
    [9.261, 11.148, 15.750],
    [9.269, 11.068, 15.237],
    [9.296, 11.072, 15.252],
    [9.296, 11.059, 14.985],
    [9.341, 11.072, 15.013],
    [9.397, 11.080, 14.891],
    [9.398, 11.085, 14.874],
    [9.506, 11.127, 14.828],
    [9.694, 11.208, 14.898],
    [9.691, 11.310, 14.975],
    [9.790, 11.406, 14.998],
    [9.794, 11.392, 15.044],
    [9.840, 11.416, 14.980],
    [9.872, 11.474, 15.072],
    [9.929, 11.537, 15.115],
    [9.955, 11.552, 15.086],
    [9.995, 11.549, 15.164],
    [10.102, 11.673, 15.292],
    [10.169, 11.749, 15.154],
    [10.478, 12.064, 15.519]])


# interp1(nTable, FmaxTable(:,ip), n, 'pchip') for every table column;
# NaN outside the table range, as in MATLAB.
_pchip2 = [PchipInterpolator(_nTable2, _FmaxTable2[:, i], extrapolate=False)
           for i in range(_FmaxTable2.shape[1])]
_pchip3 = [PchipInterpolator(_nTable3, _FmaxTable3[:, i], extrapolate=False)
           for i in range(_FmaxTable3.shape[1])]


def _critical(pchips, n):
    return np.array([float(f(n)) for f in pchips])


def _finv(q, dfn, dfd):
    return fdist.ppf(q, dfn, dfd)


def _fcdf(x, dfn, dfd):
    return fdist.cdf(x, dfn, dfd)


def cpdFmax2pCp2(Fmax, n):
    p = np.nan
    if np.isnan(Fmax) or np.isnan(n) or n < 10:
        return p

    FmaxCritical = _critical(_pchip2, n)
    if Fmax < FmaxCritical[0]:
        fAdj = _finv(0.90, 3, n) * Fmax / FmaxCritical[0]
        p = 2 * (1 - _fcdf(fAdj, 3, n))
        if p > 1:
            p = 1
        return p
    if Fmax > FmaxCritical[-1]:
        # (sic) the MATLAB code scales by FmaxCritical(3), not (end)
        fAdj = _finv(0.995, 3, n) * Fmax / FmaxCritical[2]
        p = 2 * (1 - _fcdf(fAdj, 3, n))
        if p < 0:
            p = 0
        return p
    return interp1_pchip(FmaxCritical, 1 - _pTable2, Fmax)


def cpdFmax2pCp3(Fmax, n):
    p = np.nan
    if np.isnan(Fmax) or np.isnan(n) or n < 10:
        return p

    FmaxCritical = _critical(_pchip3, n)
    if Fmax < FmaxCritical[0]:
        fAdj = _finv(0.95, 3, n) * Fmax / FmaxCritical[0]
        p = 2 * (1 - _fcdf(fAdj, 3, n))
        if p > 1:
            p = 1
        return p
    if Fmax > FmaxCritical[2]:
        fAdj = _finv(0.995, 3, n) * Fmax / FmaxCritical[2]
        p = 2 * (1 - _fcdf(fAdj, 3, n))
        if p < 0:
            p = 0
        return p
    return interp1_pchip(FmaxCritical, 1 - _pTable3, Fmax)
