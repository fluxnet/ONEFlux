"""Small re-implementations of the MATLAB built-ins used by the ustar_cp code.

Only what the translated programs need, with MATLAB semantics (not numpy's)
where the two differ: percentile definition, rounding, datenum/datevec for
year 0, 'pchip' interpolation, regress() confidence intervals.

Compatible with Python 2.7 and Python 3.
"""
from __future__ import division, print_function

import numpy as np
from scipy import stats
from scipy.interpolate import PchipInterpolator

EPS = np.finfo(float).eps

# datenum(1970,1,1) in MATLAB
_DATENUM_1970 = 719529


def round_half_away(x):
    """MATLAB round(): halves are rounded away from zero."""
    x = np.asarray(x, dtype=float)
    return np.sign(x) * np.floor(np.abs(x) + 0.5)


def nanmedian(x, axis=None):
    x = np.asarray(x, dtype=float)
    with np.errstate(all='ignore'):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            return np.nanmedian(x, axis=axis)


def nanmean(x, axis=None):
    """MATLAB nanmean(x) = mean(x,'omitnan'): the sum is accumulated one element after the other, from the top
    (MATLAB R2018a does, checked bit for bit on 12000 columns of up to 40 values), whereas
    np.nanmean adds pairwise in blocks and differs by 1 ulp in about 40% of the columns."""
    x = np.asarray(x, dtype=float)
    valid = ~np.isnan(x)
    z = np.where(valid, x, 0.0)
    if axis is None:
        z = z.ravel()
        valid = valid.ravel()
        axis = 0
    if z.shape[axis] == 0:
        s = np.zeros(np.delete(np.array(z.shape), axis))
    else:
        s = np.take(np.cumsum(z, axis=axis), -1, axis=axis)
    cnt = valid.sum(axis=axis).astype(float)
    with np.errstate(all='ignore'):
        return s / cnt


def matlab_sum(x):
    """MATLAB sum(x) of a vector: the elements are added one after the other from the first.  This is what MATLAB
    R2018a does for any length (checked bit for bit up to 5000 elements).  np.sum/np.mean add pairwise from 8 elements on and differ
    by 1 ulp in many cases; for the means of the bins of fcBin (a few tens of values) that is enough to change Cp."""
    x = np.asarray(x, dtype=float).ravel()
    if x.size == 0:
        return 0.0
    return float(np.cumsum(x)[-1])


def matlab_mean(x):
    """MATLAB mean(x) of a vector: matlab_sum(x)/length(x) (NaN for an empty vector)."""
    x = np.asarray(x, dtype=float).ravel()
    if x.size == 0:
        return float('nan')
    return matlab_sum(x) / x.size


def matlab_max(a):
    """[v, i] = max(a) for a vector: NaNs ignored, first maximum wins,
    all-NaN gives (NaN, 0) like MATLAB (index 1 -> 0 here)."""
    a = np.asarray(a, dtype=float)
    valid = ~np.isnan(a)
    if not valid.any():
        return np.nan, 0
    i = int(np.argmax(np.where(valid, a, -np.inf)))
    return a[i], i


def colon(start, step, stop):
    """MATLAB start:step:stop for a positive step (row vector).

    Rounding follows MATLAB: the elements of the first half are start+k*step,
    those of the second half are counted back from the end (stop-(n-k)*step)
    and, when the number of steps is even, the middle element is exactly
    (start+end)/2.  (Checked bit for bit against MATLAB R2018a for 0:100/n:100,
    n=2..500.)
    """
    if not np.isfinite(step):          # MATLAB: 0:Inf:100 is just 0
        return np.array([start]) if start <= stop else np.empty(0)
    n = int(np.floor((stop - start) / step * (1 + 4 * EPS) + 4 * EPS))
    k = np.arange(n + 1, dtype=float)
    end = stop if abs(start + n * step - stop) <= 4 * EPS * max(abs(stop), abs(start), 1.0) \
        else start + n * step
    v = start + k * step
    h = (n + 1) // 2
    v[h:] = end - (n - k[h:]) * step
    if n % 2 == 0:
        v[n // 2] = (start + end) / 2.0
    return v


def prctile(x, p):
    """MATLAB (Statistics Toolbox) prctile for a vector x; NaNs are ignored, with the arithmetic of MATLAB R2018a.

    The k-th sorted value is the 100*(k-0.5)/n percentile; values in between are linearly interpolated, values
    outside are clamped to min/max.  Same formulas as toolbox/stats/stats/prctile.m of R2018a (interpColsSame and
    the median shortcut): y = (0.5+r)*x(k+1) + (0.5-r)*x(k), exact hits and identical neighbours copied.  The
    rounding matters because the stratum limits are compared (>=, <=) with data that are often exactly equal to
    them; verified bit for bit against MATLAB R2018a on 400 vectors.
    """
    x = np.asarray(x, dtype=float).ravel()
    x = np.sort(x[~np.isnan(x)])
    n = x.size
    p = np.atleast_1d(np.asarray(p, dtype=float))
    if n == 0:
        return np.full(p.shape, np.nan)
    if p.size == 1 and p[0] == 50:                    # the fast median of the toolbox
        if n % 2:
            return np.array([x[(n + 1) // 2 - 1]])
        return np.array([(x[n // 2 - 1] + x[n // 2]) / 2.0])
    r = (p / 100.0) * n
    bad = np.isnan(r)                                 # NaN percentage -> NaN
    r = np.where(bad, 1.0, r)
    k = np.floor(r + 0.5)
    kp1 = k + 1
    r = r - k
    k = np.where(k < 1, 1, k)
    kp1 = np.minimum(kp1, n)
    ki = np.minimum(k, n).astype(int) - 1
    kpi = kp1.astype(int) - 1
    y = (0.5 + r) * x[kpi] + (0.5 - r) * x[ki]
    y = np.where(r == -0.5, x[ki], y)                 # values hit exactly are copied
    y = np.where(x[ki] == x[kpi], x[ki], y)           # identical values are copied
    return np.where(bad, np.nan, y)

# numpy >= 1.14 accepts rcond=None (machine precision * max(M, N)); older
# versions (ONEFlux pins numpy < 1.16, so 1.11-1.15 are possible) only accept
# a number: -1 means machine precision.
_LSTSQ_RCOND = None if np.lib.NumpyVersion(np.__version__) >= '1.14.0' else -1


def lstsq(A, y):
    """MATLAB A\\y for a (full rank or not) least-squares problem."""
    return np.linalg.lstsq(A, y, rcond=_LSTSQ_RCOND)[0]


def regress(y, X, alpha=0.05):
    """b, bint = regress(y, X): OLS coefficients and (1-alpha) CIs."""
    y = np.asarray(y, dtype=float).ravel()
    n, p = X.shape
    b = lstsq(X, y)
    resid = y - X.dot(b)
    rss = float(resid.dot(resid))
    dof = n - p
    bint = np.full((p, 2), np.nan)
    try:
        R = np.linalg.qr(X, mode='r')
        Rinv = np.linalg.inv(R)
        stdb = np.sqrt(np.sum(Rinv ** 2, axis=1) * rss / dof)
        tcrit = stats.t.ppf(1 - alpha / 2.0, dof)
        bint[:, 0] = b - tcrit * stdb
        bint[:, 1] = b + tcrit * stdb
    except (np.linalg.LinAlgError, ZeroDivisionError, ValueError):
        pass
    return b, bint


def interp1_pchip(xp, yp, xq):
    """interp1(xp, yp, xq, 'pchip') for scalar xq; NaN outside the range."""
    xp = np.asarray(xp, dtype=float)
    yp = np.asarray(yp, dtype=float)
    if np.isnan(xq) or np.isnan(xp).any() or xq < xp[0] or xq > xp[-1]:
        return np.nan
    try:
        return float(PchipInterpolator(xp, yp)(xq))
    except ValueError:
        return np.nan


def corrcoef_p(x, y):
    """r, p of corrcoef(x, y); NaN if any input is NaN (as in MATLAB)."""
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    if x.size < 3 or np.isnan(x).any() or np.isnan(y).any():
        return np.nan, np.nan
    if np.std(x) == 0 or np.std(y) == 0:
        return np.nan, np.nan
    r, p = stats.pearsonr(x, y)
    return r, p


# ---------------------------------------------------------------------------
# datenum / datevec (proleptic Gregorian calendar, year 0 included)
# ---------------------------------------------------------------------------

def _days_from_civil(y, m, d):
    y = np.asarray(y, dtype=np.int64)
    m = np.asarray(m, dtype=np.int64)
    d = np.asarray(d, dtype=np.int64)
    y = y - (m <= 2)
    era = np.floor_divide(y, 400)
    yoe = y - era * 400
    mp = (m + 9) % 12
    doy = (153 * mp + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z):
    z = np.asarray(z, dtype=np.int64) + 719468
    era = np.floor_divide(z, 146097)
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = np.where(mp < 10, mp + 3, mp - 9)
    y = y + (m <= 2)
    return y, m, d


def datenum(y, m, d):
    """MATLAB datenum(y,m,d) (d may be fractional); datenum(0,1,1) == 1."""
    d = np.asarray(d, dtype=float)
    di = np.floor(d)
    return _days_from_civil(y, m, di.astype(np.int64)) + _DATENUM_1970 + (d - di)


def datevec(t):
    """y,m,d,h,mi,s of serial date numbers t (seconds rounded to ms)."""
    t = np.asarray(t, dtype=float)
    days = np.floor(t)
    ms = np.round((t - days) * 86400000.0).astype(np.int64)
    carry = ms >= 86400000
    days = days + carry
    ms = np.where(carry, 0, ms)
    y, m, d = _civil_from_days(days.astype(np.int64) - _DATENUM_1970)
    h = ms // 3600000
    mi = (ms % 3600000) // 60000
    s = (ms % 60000) / 1000.0
    return y, m, d, h, mi, s
