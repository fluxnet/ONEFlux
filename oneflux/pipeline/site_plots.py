'''
Data check plots

For license information:
see LICENSE file or headers in oneflux.__init__.py

NOTES
  - NEE/GPP/RECO one per res (HH, DD, ..), REF, MEAN, all percentile + QC (availability)
  - LE/H original, corr (25+75) (HH)
  - (good to have) NEE with NIGHT/DAY flags (HH and/or DD)
  - (good to have) u* threshold distribution, VUT and CUT
  - (good to have) meteo


@author: Gilberto Pastorello
@contact: gzpastorello@lbl.gov
@date: Dec 10, 2015
'''

import sys
import os
import logging
import textwrap
import numpy

import matplotlib
matplotlib.rcParams['path.simplify'] = False  # removes smoothing, force plotting all points
#matplotlib.use('macosx')

from datetime import datetime
from scipy import integrate, interpolate, stats, polyfit, polyval
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas
from matplotlib.figure import Figure
from matplotlib import pyplot, gridspec, dates, ticker

from oneflux import ONEFluxError
from oneflux.pipeline.variables_codes import FULL_D
from oneflux.pipeline.common import RESOLUTION_LIST, PRODFILE_TEMPLATE, PRODFILE_AUX_TEMPLATE, \
                                    PRODFILE_YEARS_TEMPLATE, PRODFILE_FIGURE_TEMPLATE, INTTEST, \
                                    FULLSET_STR,PRODFILE_AUX_TEMPLATE_F
from oneflux.pipeline.aux_info_files import load_ustar_cut, load_ustar_vut
from oneflux.pipeline.site_data_product import get_headers

log = logging.getLogger(__name__)

STRTEST_STANDARD = ['TIMESTAMP', 'TIMESTAMP_START', 'TIMESTAMP_END']
INTTEST_STANDARD = {}
NFULL_D = {k.lower():v for k, v in FULL_D.iteritems()}

for res, l in INTTEST.iteritems():
    nl = []
    for item in l:
        nitem = NFULL_D.get(item, None)
        if nitem is not None:
            nl.append(nitem)
    INTTEST_STANDARD[res] = nl

DPI = 100
COLOR_QC = 'lightskyblue'
COLOR_MEAN = 'darkorange'
COLOR_U50 = 'indigo'
COLOR_REF = 'black'
COLOR_RNG = 'grey'
COLOR_NT_U50 = 'yellow'
COLOR_NT_REF = 'maroon'
COLOR_NT_RNG = 'coral'
COLOR_DT_U50 = 'purple'
COLOR_DT_REF = 'navy'
COLOR_DT_RNG = 'steelblue'

def load_years(siteid, sitedir, version_data, version_processing, prodfile_years_template=PRODFILE_YEARS_TEMPLATE):
    prodfile_years = prodfile_years_template.format(s=siteid, sd=sitedir, vd=version_data, vp=version_processing)
    if not os.path.isfile(prodfile_years):
        raise ONEFluxError("{s}: product site years file not found: {f}".format(s=siteid, f=prodfile_years))
    with open(prodfile_years, 'r') as f:
        lines = f.readlines()
    #header = lines[0].strip.split(',')
    first_year, last_year = lines[1].strip().split(',')
    first_year, last_year = int(first_year.strip()), int(last_year.strip())

    return first_year, last_year

def get_dtype(variable, resolution):
    for s in STRTEST_STANDARD:
        if s.lower() in variable.lower():
            return 'a25'
    for s in INTTEST_STANDARD[resolution]:
        if s.lower() == variable.lower():
            return 'i8'
    return 'f8'

def get_fill_value(dtype):
    if dtype == 'a25':
        return ''
    elif dtype == 'i8':
        return -9999
    else:
        return numpy.NaN

def load_data_file(filename, resolution):
    log.debug("Loading: {f}".format(f=filename))
    headers = get_headers(filename=filename)
    dtype = [(h, get_dtype(h, resolution)) for h in headers]
    fill_values = [get_fill_value(dtype=d[1]) for d in dtype]
    data = numpy.genfromtxt(fname=filename, dtype=dtype, names=True, delimiter=",", skip_header=0, missing_values='-9999,-9999.0,-6999,-6999.0, ', usemask=True)
    data = numpy.atleast_1d(data)
    return numpy.ma.filled(data, fill_values)

# from here

import argparse
import logging
import math
import os
import warnings
import pandas as pd

# harmless pandas performance warning triggered by repeated column
# assignment on wide dataframes (hundreds of columns); doesn't affect results
warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import matplotlib.gridspec as gridspec
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas

def auxnee_plots(csv_path, out_path="aux_plots.png", hh_csv=None, yy_csv=None, log_level="INFO",log=None, siteid=None):
    """Generate the u*-threshold diagnostic plots (1, 2, 3a) from a FLUXNET BIF
    csv file (GRP_UST_THR and GRP_FLUX_REF groups), saved as a single PNG in out_path.

    csv_path is the BIF file (e.g. "ICOSETC_<site>_FLUXNET_BIF_<fy>-<ly>_v<vp>_r<vd>.csv").

    Returns the path of the saved PNG.
    """
    if log is None:
        log = logging.getLogger("auxnee_plots")

    if not os.path.exists( os.path.dirname(out_path) ):
        os.makedirs( os.path.dirname(out_path) )

    log.info("output file will be: %s", out_path)

    log.info("reading csv: %s", csv_path)
    df = pd.read_csv(csv_path)
    log.info("csv loaded: %d rows, %d columns", df.shape[0], df.shape[1])

    # ---------------------------------------------------------------
    # Every row needed by plots 1, 2 and 3a must be present in the file.
    # All the missing ones are reported before aborting.
    # ---------------------------------------------------------------
    required_rows = [
        ("GRP_UST_THR", ["USTAR_PERCENTILE", "USTAR_THRESHOLD", "USTAR_VERSION", "USTAR_PERCENTILE_YEAR",
                         "USTAR_MP_SUCCESS_RUN", "USTAR_MP_SUCCESS_RUN_YEAR",
                         "USTAR_CP_SUCCESS_RUN", "USTAR_CP_SUCCESS_RUN_YEAR"]),
        ("GRP_FLUX_REF", ["REF_VARIABLE", "REF_TIME_RESOLUTION", "REF_VERSION", "REF_YEAR", "REF_USTAR_THRESHOLD"]),
    ]
    missing_rows = False
    for group, variables in required_rows:
        present = set(df.loc[df["VARIABLE_GROUP"] == group, "VARIABLE"])
        for variable in variables:
            if variable not in present:
                log.error("no rows found for %s / %s in the input file", group, variable)
                missing_rows = True

    # specific values needed inside the rows found above
    required_values = [
        ("GRP_FLUX_REF", "REF_VARIABLE", "NEE"),
        ("GRP_FLUX_REF", "REF_TIME_RESOLUTION", "HH"),
        ("GRP_FLUX_REF", "REF_VERSION", "CUT"),
        ("GRP_FLUX_REF", "REF_VERSION", "VUT"),
        ("GRP_UST_THR", "USTAR_VERSION", "CUT"),
        ("GRP_UST_THR", "USTAR_VERSION", "VUT"),
    ]
    for group, variable, value in required_values:
        sub = df[(df["VARIABLE_GROUP"] == group) & (df["VARIABLE"] == variable)]
        if len(sub) and not (sub["DATAVALUE"].astype(str).str.strip() == value).any():
            log.error("no rows found with %s / %s = %s in the input file", group, variable, value)
            missing_rows = True

    if missing_rows:
        log.error("required rows missing from the input file; aborting")
        raise SystemExit(1)

    def to_wide(group):
        """One row per GROUP_ID, one column per VARIABLE, for a VARIABLE_GROUP."""
        sub = df[df["VARIABLE_GROUP"] == group]
        return sub.pivot_table(index="GROUP_ID", columns="VARIABLE", values="DATAVALUE", aggfunc="first")

    # ---------------------------------------------------------------
    # GRP_UST_THR: bootstrap thresholds (VUT per year, CUT without year)
    # and SUCCESS_RUN flags per year/method
    # ---------------------------------------------------------------
    ust_all = to_wide("GRP_UST_THR")
    ust = ust_all[ust_all["USTAR_VERSION"].isin(["CUT", "VUT"])].copy()
    ust["USTAR_PERCENTILE"] = ust["USTAR_PERCENTILE"].astype(float)
    ust["USTAR_THRESHOLD"] = ust["USTAR_THRESHOLD"].astype(float)

    # GRP_FLUX_REF: NEE reference thresholds, one GROUP_ID per resolution/version/year
    ref = to_wide("GRP_FLUX_REF")
    ref = ref[ref["REF_VARIABLE"] == "NEE"].copy()
    ref["REF_USTAR_THRESHOLD"] = ref["REF_USTAR_THRESHOLD"].astype(float)
    ref["REF_YEAR"] = pd.to_numeric(ref["REF_YEAR"], errors="coerce")

    # SUCCESS_RUN: {method: {year: value}}
    sr = {}
    for method, var in [("USTAR_MP_METHOD", "USTAR_MP"), ("USTAR_CP_METHOD", "USTAR_CP")]:
        vals = ust_all[var + "_SUCCESS_RUN"].dropna().astype(float)
        yrs = ust_all[var + "_SUCCESS_RUN_YEAR"].dropna().astype(float).astype(int)
        sr[method] = {int(yrs[g]): vals[g] for g in vals.index if g in yrs.index}

    # ---------------------------------------------------------------
    # Years are read from the data itself instead of being hardcoded,
    # so the script adapts to any number of years automatically.
    # ---------------------------------------------------------------
    year_set = set(int(float(y)) for y in ust.loc[ust["USTAR_VERSION"] == "VUT", "USTAR_PERCENTILE_YEAR"].dropna().unique())
    year_set |= set(int(y) for y in ref.loc[ref["REF_VERSION"] == "VUT", "REF_YEAR"].dropna().unique())
    for d in sr.values():
        year_set |= set(d.keys())
    years = sorted(year_set)
    log.info("years found in data: %s", years)
    if not years:
        log.error("no valid years found in the input file; aborting")
        raise SystemExit(1)

    n_nd = "-9999 (CUT)"
    year_labels = [str(y) for y in years]           # x-axis categories of every plot (CUT is drawn as lines)

    # Cove categorical palette (fixed order, never cycled)
    cove = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]

    # Threshold values equal to -9999 in the input are missing values and are
    # never drawn (plots 2 and 3a).
    NODATA = -9999

    def drop_missing(xs, ys):
        """Return (xs, ys) without the points whose y is -9999."""
        ok = [(x, y) for x, y in zip(xs, ys) if y != NODATA]
        return [p[0] for p in ok], [p[1] for p in ok]

    def ref_series(res):
        """{year label: threshold} for one time resolution (HH, DD, ...), plus the CUT value."""
        r = ref[ref["REF_TIME_RESOLUTION"] == res]
        vut = r[r["REF_VERSION"] == "VUT"]
        out = {str(int(y)): t for y, t in zip(vut["REF_YEAR"], vut["REF_USTAR_THRESHOLD"])}
        cut = r.loc[r["REF_VERSION"] == "CUT", "REF_USTAR_THRESHOLD"]
        out[n_nd] = cut.iloc[0] if len(cut) else None
        return out

    def get_ustar50_data():
        """USTAR50 = bootstrap threshold at percentile 50.0: VUT per year + CUT."""
        p50 = ust[ust["USTAR_PERCENTILE"] == 50.0]
        vut = p50[p50["USTAR_VERSION"] == "VUT"]
        out = {str(int(float(y))): t for y, t in zip(vut["USTAR_PERCENTILE_YEAR"], vut["USTAR_THRESHOLD"])}
        cut = p50.loc[p50["USTAR_VERSION"] == "CUT", "USTAR_THRESHOLD"]
        out[n_nd] = cut.iloc[0] if len(cut) else None
        return out

    def get_bootstrap_data():
        """{(var, ts): {"percentile": [...], "threshold": [...]}}, ordered by GROUP_ID.
        USTAR_CUT has no year: it is stored under ts = -9999."""
        out = {}
        for y in years:
            s = ust[(ust["USTAR_VERSION"] == "VUT") & (ust["USTAR_PERCENTILE_YEAR"].astype(float) == y)].sort_index()
            log.debug("bootstrap USTAR_VUT @ %s: %d points", y, len(s))
            out[("USTAR_VUT", y)] = {"percentile": s["USTAR_PERCENTILE"].tolist(),
                                     "threshold": s["USTAR_THRESHOLD"].tolist()}
        s = ust[ust["USTAR_VERSION"] == "CUT"].sort_index()
        out[("USTAR_CUT", NODATA)] = {"percentile": s["USTAR_PERCENTILE"].tolist(),
                                      "threshold": s["USTAR_THRESHOLD"].tolist()}
        return out

    log.info("extracting data for plot3a (HH reference thresholds and USTAR50)")
    hh_ref = ref_series("HH")
    ustar50_nee = get_ustar50_data()

    log.info("extracting bootstrap data for plot2 (USTAR_VUT / USTAR_CUT)")
    bootstrap = get_bootstrap_data()

    # ---------------------------------------------------------------
    # Global Y-limits shared by every USTAR_THRESHOLD panel (plot3a, plot2):
    # every NEE reference threshold (all resolutions) and every bootstrap point.
    # ---------------------------------------------------------------
    all_thresholds = [t for t in ref["REF_USTAR_THRESHOLD"] if t != NODATA]
    for d in bootstrap.values():
        all_thresholds.extend(t for t in d["threshold"] if t != NODATA)

    if not all_thresholds:
        log.error("no USTAR_THRESHOLD values found anywhere in the file; aborting")
        raise SystemExit(1)

    y_pad = 0.1 * (max(all_thresholds) - min(all_thresholds))
    y_min = min(all_thresholds) - y_pad
    y_max = max(all_thresholds) + y_pad
    log.info("shared y-axis range for plot3a/plot2: [%.4f, %.4f]", y_min, y_max)

    # Specific bootstrap percentiles highlighted on plot (2): the one
    # corresponding to USTAR50 (the 50th percentile, black) plus 21.25 and
    # 71.25 (both green).
    highlight_green = cove[2]
    highlight_percentiles = {21.25: highlight_green, 50.0: "black", 71.25: highlight_green}

    # ---------------------------------------------------------------
    # Figure layout (3x1, single column): plot1, plot2, plot3a
    # built with GridSpec instead of plt.subplots().
    # ---------------------------------------------------------------
    log.info("building figure (GridSpec, 3 stacked plots)")
    figure = plt.figure()
    site_prefix = "%s " % siteid if siteid else ""
    figure.text(.5, .97, "%s%d-%d - u* threshold diagnostics" % (site_prefix, years[0], years[-1]),
                horizontalalignment="center", fontsize="x-large")
    figure.set_figwidth(6)
    figure.set_figheight(13)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(28, 1)
    gs.update(left=0.12, right=0.96, hspace=0.2, top=0.94, bottom=0.04)

    subplot1 = 0
    subplot2 = subplot1 + 4                   # plot1: rows 0:4
    subplot3 = subplot2 + 1
    subplot4 = subplot3 + 10                  # plot2: rows 5:15
    subplot5 = subplot4 + 1
    subplot6 = subplot5 + 10                  # plot3a: rows 16:26
    subplot7 = subplot6 + 2                   # empty rows below plot3a

    axes = [
        plt.subplot(gs[subplot1:subplot2, 0]),
        plt.subplot(gs[subplot3:subplot4, 0]),
        plt.subplot(gs[subplot5:subplot6, 0]),
    ]
    fig = figure

    def thinned_tick_labels(labels, max_labels=12):
        """Keep every Nth label (N chosen dynamically from the label count) so
        labels never overlap regardless of how many categories there are.
        The first category and the last are always kept."""
        n = len(labels)
        if n <= max_labels:
            return list(labels)
        step = int(math.ceil((n - 1) / float(max_labels - 1)))  # float division: avoid Python 2 truncation
        keep = set(range(0, n, step))
        keep.add(0)
        keep.add(n - 1)
        log.debug("%d x-axis categories exceed max_labels=%d: showing every %d-th label", n, max_labels, step)
        return [lab if i in keep else "" for i, lab in enumerate(labels)]

    def style_axis(ax, y_label, y_min=y_min, y_max=y_max, categories=None):
        """categories=None uses year_labels, so every panel shares the same x-axis."""
        cats = categories if categories is not None else year_labels
        n = len(cats)
        margin = 1.0 / 3.0  # float division: in Python 2, "1 / 3" truncates to 0
        xmin, xmax = -margin, (n - 1) + margin
        ax.set_xlim(xmin, xmax)
        ax.set_xticks(range(n))
        shown_labels = thinned_tick_labels(cats, max_labels=12)
        rotate = 45 if len(shown_labels) > 6 else 0
        ax.set_xticklabels(shown_labels, fontsize=9, rotation=rotate,
                            ha="right" if rotate else "center")
        ax.set_xlabel("TIMESTAMP", fontsize=9)
        ax.set_ylim(y_min, y_max)
        ax.set_ylabel(y_label, fontsize=9)
        ax.grid(True, color="#e1e0d9", linewidth=0.6)
        ax.set_axisbelow(True)

    # --- Plot1: SUCCESS_RUN for USTAR_MP_METHOD / USTAR_CP_METHOD ---
    # the -9999 (CUT) category is never present for SUCCESS_RUN, so this
    # panel uses a year-only x-axis (no extra category, no placeholder).
    log.info("drawing plot (1) USTAR_MP_METHOD and USTAR_CP_METHOD")
    ax = axes[0]
    # Y axis: one row per method; marker shape/color encodes the SUCCESS_RUN value.
    methods = ["USTAR_CP_METHOD", "USTAR_MP_METHOD"]
    method_labels = ["CP", "MP"]
    run_styles = {1: ("o", cove[2], "SUCCESS_RUN = 1"), 0: ("x", "red", "SUCCESS_RUN = 0")}
    line_markers = {"x", "+"}
    for row, var in enumerate(methods):
        for run_value, (marker, color, _) in run_styles.items():
            xs = [years.index(ts) for ts, v in sr[var].items()
                  if ts in years and int(v) == run_value]
            ys = [row] * len(xs)
            if marker in line_markers:
                ax.scatter(xs, ys, marker=marker, s=90, color=color, linewidths=1.8)
            else:
                ax.scatter(xs, ys, marker=marker, s=90, facecolors=color, edgecolors=color)
    style_axis(ax, "METHOD", y_min=-0.5, y_max=len(methods) - 0.5, categories=year_labels)
    ax.set_yticks(range(len(methods)))
    ax.set_yticklabels(method_labels, fontsize=8)
    handles = [plt.Line2D([0], [0], marker=m, linestyle="", markerfacecolor=c,
                          markeredgecolor=c, markersize=7)
               for m, c, _ in run_styles.values()]
    ax.set_ylim(-0.5, len(methods) - 0.5 + 0.5)  # headroom for the legend
    ax.legend(handles, [lab for _, _, lab in run_styles.values()], fontsize=7,
              loc="upper right", ncol=2, frameon=False)
    ax.set_title("USTAR_MP_METHOD and USTAR_CP_METHOD", fontsize=10)

    # --- Plot3a: NEE, HH reference thresholds (red crosses) + USTAR50 (black dots);
    # the CUT values are drawn as two horizontal lines (alpha 0.3) ---
    log.info("drawing plot (3a) NEE_CUT_REF and NEE_VUT_REF (REF + USTAR50)")
    ax = axes[2]
    cut_alpha = 0.5
    cut_lw = 3

    def year_points(series):
        xs = [i for i, lab in enumerate(year_labels) if series.get(lab) is not None]
        ys = [series[year_labels[i]] for i in xs]
        return drop_missing(xs, ys)

    xs, ys = year_points(hh_ref)
    ax.scatter(xs, ys, marker="x", s=130, color="red", linewidths=1.8)
    xs, ys = year_points(ustar50_nee)
    ax.scatter(xs, ys, marker="o", s=30, facecolors="black", edgecolors="black")
    for series, color in ((hh_ref, "red"), (ustar50_nee, "black")):
        v = series.get(n_nd)
        if v is not None and v != NODATA:
            ax.axhline(v, color=color, alpha=cut_alpha, linewidth=cut_lw, zorder=1)
    style_axis(ax, "USTAR_THRESHOLD (m/s)", categories=year_labels)
    neutral = "#52514e"
    handles = [plt.Line2D([0], [0], marker="x", linestyle="", markerfacecolor=neutral,
                          markeredgecolor=neutral, markersize=8),
               plt.Line2D([0], [0], marker="o", linestyle="", markerfacecolor="black",
                          markeredgecolor="black", markersize=6),
               plt.Line2D([0], [0], color="red", alpha=cut_alpha, linewidth=cut_lw),
               plt.Line2D([0], [0], color="black", alpha=cut_alpha, linewidth=cut_lw)]
    ax.legend(handles, ["REF (VUT)", "USTAR50 (VUT)", "REF (CUT)", "USTAR50 (CUT)"], fontsize=7,
              loc="upper left", frameon=False)
    ax.set_title("NEE_CUT_REF and NEE_VUT_REF", fontsize=10)

    # --- Plot2: USTAR_VUT / USTAR_CUT bootstrap, by TIMESTAMP ---
    log.info("drawing plot (2) USTAR_VUT and USTAR_CUT")
    ax = axes[1]
    for ts in years:
        color = cove[0]
        d = bootstrap[("USTAR_VUT", ts)]
        x = year_labels.index(str(ts))
        thr = d["threshold"]
        perc = d["percentile"]
        xs = [x] * len(thr)
        xs, ys = drop_missing(xs, thr)
        ax.scatter(xs, ys, marker="o", s=25, facecolors=color, edgecolors=color, alpha=0.3, zorder=2)
        # highlight the points at percentile 21.25, 50.0 (USTAR50) and 71.25
        for p, t in zip(perc, thr):
            if p in highlight_percentiles and t != NODATA:
                ax.scatter([x], [t], marker="o", s=50, facecolors=highlight_percentiles[p],
                           edgecolors="black", linewidths=1.0, zorder=3)
    # CUT: only the highlighted percentiles, as horizontal lines (alpha 0.3)
    d = bootstrap[("USTAR_CUT", NODATA)]
    for p, t in zip(d["percentile"], d["threshold"]):
        if p in highlight_percentiles and t != NODATA:
            ax.axhline(t, color=highlight_percentiles[p], alpha=cut_alpha, linewidth=cut_lw, zorder=1)
    style_axis(ax, "USTAR_THRESHOLD (m/s)")
    highlight_handles = [
        plt.Line2D([0], [0], marker="o", linestyle="", markerfacecolor="black",
                   markeredgecolor="black", markersize=7),
        plt.Line2D([0], [0], marker="o", linestyle="", markerfacecolor=highlight_green,
                   markeredgecolor="black", markersize=7),
        plt.Line2D([0], [0], color="black", alpha=cut_alpha, linewidth=cut_lw),
        plt.Line2D([0], [0], color=highlight_green, alpha=cut_alpha, linewidth=cut_lw),
    ]
    highlight_labels = ["USTAR50 (VUT)", "perc. 21.25 and 71.25 (VUT)", "USTAR50 (CUT)", "perc. 21.25 and 71.25 (CUT)"]
    ax.legend(highlight_handles, highlight_labels, fontsize=7, loc="upper left", frameon=False)
    ax.set_title("USTAR_VUT and USTAR_CUT", fontsize=10)

    # plots 1 and 2 share the x-axis with plot 3a: hide their x tick labels and label
    for ax in axes[:2]:
        ax.tick_params(axis="x", labelbottom=False)
        ax.set_xlabel("")

    log.info("saving figure to %s", out_path)
    fig.savefig(out_path, dpi=150)
    log.info("Plot created: '%s' (years: %s)", out_path, years)
    return out_path

# to here
def dict_plot(x_timestamps=None,x_data=None,var_name_mds=None,var_name_era=None,var_name_f=None,
                                            linestyle_mds=None,linewidth_mds=None,marker_mds=None,markersize_mds=None,
                                            linestyle_era=None,linewidth_era=None,marker_era=None,markersize_era=None,
                                            linestyle_f=None,linewidth_f=None,marker_f=None,markersize_f=None,
                                            var_name_mds_qc = None,isHH=0):
    
    xx_dict = {'ts': x_timestamps,'lines': []}
    
    if ((not var_name_era is None)and(var_name_era in list(x_data.dtype.names))and(not var_name_era == '')):
        xx_dict['lines'].append({'label': var_name_era, 'data': x_data[var_name_era],'color': COLOR_DT_RNG, 'alpha': 1,
        'linestyle': linestyle_era, 'linewidth': linewidth_era, 'marker': marker_era,"markersize": markersize_era})
    
    if ((not var_name_mds is None)and(var_name_mds in list(x_data.dtype.names))and(not var_name_mds == '')):
        xx_dict['lines'].append({'label': var_name_mds, 'data': x_data[var_name_mds],'color': COLOR_NT_RNG, 'alpha': 1,
            'linestyle': linestyle_mds, 'linewidth': linewidth_mds, 'marker': marker_mds,"markersize": markersize_mds})
    
    if ((not var_name_f is None)and(var_name_f in list(x_data.dtype.names))and(not var_name_f == '')):
        xx_dict['lines'].append({'label': var_name_f, 'data': x_data[var_name_f],'color': COLOR_REF, 'alpha': 1,
        'linestyle': linestyle_f, 'linewidth': linewidth_f, 'marker': marker_f,"markersize": markersize_f})
    
    if ((not var_name_mds_qc is None)and(var_name_mds_qc in list(x_data.dtype.names))and(not var_name_mds_qc == '')):
        xx_dict['qc'] = {'label': var_name_mds_qc, 'data': x_data[var_name_mds_qc],'color': COLOR_QC, 'alpha': 1, 'linestyle': '', 'linewidth': 2, 'marker': ''}
        if isHH == 1:
            xx_dict = replaceQC(xx_dict,var_name_mds_qc)
                    
    return xx_dict
    
def replaceQC(xx_dict,var_name_mds_qc):
    # replace QC == 0 and QC == 1 with 1 otherwise 0 if time resolution is HH
    log.debug("var_name_mds_qc: %s" % (var_name_mds_qc))
    x_to_fix = xx_dict['qc']['data'].copy()
    log.debug("Type of x_to_fix: %s" % type(x_to_fix))
    log.debug("Type of var_name_mds_qc: %s %s %s" % (type(var_name_mds_qc), "| Value:", var_name_mds_qc))
    unique_v = numpy.unique(x_to_fix[~numpy.isnan(x_to_fix)])
    log.debug("time resolution HH, variable: %s; unique before replace: %s" % (var_name_mds_qc, '; '.join([str(xn) for xn in unique_v])))
    for x_u in unique_v:
        to_replace = 0
        if ((x_u == 1)or(x_u == -9999)):
            continue
        if x_u == 0:
            to_replace = 1
        log.debug("time resolution HH, variable: %s; replaced %d value%s equal to %f with %f" % (var_name_mds_qc,
                (x_to_fix == x_u).sum(),
                's' if (x_to_fix == x_u).sum() > 1 else '',
                x_u,to_replace) )
        x_to_fix[x_to_fix == x_u] = to_replace
    x_u = -9999
    to_replace = 0
    log.debug("time resolution HH, variable: %s; replaced %d value%s equal to %f with %f" % (var_name_mds_qc,
            (x_to_fix == x_u).sum(),
            's' if (x_to_fix == x_u).sum() > 1 else '',
            x_u,to_replace) )
    x_to_fix[x_to_fix == x_u] = to_replace
    unique_v = numpy.unique(x_to_fix[~numpy.isnan(x_to_fix)])
    log.debug("time resolution HH, variable: %s; unique after replace: %s" % (var_name_mds_qc, '; '.join([str(xn) for xn in unique_v])))
    xx_dict['qc']['data'] = x_to_fix.copy()
    
    return xx_dict

def scatterRegrPlot(axes_gs = None,dict_v=None,x_name=None,x_name_qc=None,y_name=None,axis_subplot=None):
    # dict_v: dictionary of data
    # vname: main variable name
    #   ts; lines; qc
    """
    x_name = '%s_F_MDS' % vname
    y_name = '%s_ERA' % vname
    x_name_qc = '%s_F_MDS_QC' % vname
    """
    log.debug("Plotting HH slope: '{f1}' vs '{f2} (qc: {f3}) '".format(f1=x_name,f2=y_name,f3 = x_name_qc))
    
    ts = dict_v['ts']
    
    for dict_data in dict_v['lines']:
        if dict_data['label'] == x_name:
            x = dict_data['data']
            color_v = dict_data['color']
        if dict_data['label'] == y_name:
            y = dict_data['data']
    
    x_qc = dict_v['qc']['data']
    
    unique_v = numpy.unique(x_qc[~numpy.isnan(x_qc)])
    to_replace = numpy.nan
    qc_messages = []
    for x_u in unique_v:
        if x_u == 0:
            continue
        n_replaced = (x_qc == x_u).sum()
        qc_message = "time resolution HH, variable: %s; %d / %d values (%.2f%%) equal to %f (paired values in %s and %s replaced with numpy.nan)" % (
            x_name_qc, n_replaced, len(x_qc), 100.0 * n_replaced / len(x_qc), x_u, x_name, y_name)
        log.debug(qc_message)
        qc_messages.append(qc_message)
        x[x_qc == x_u] = to_replace
        y[x_qc == x_u] = to_replace

    # Remove the positions where at least one of the two arrays has numpy.nan
    mask = ~numpy.isnan(x) & ~numpy.isnan(y)

    axes_gs.set_ylabel('{l} (HH)'.format(l=y_name))
    if x_name.endswith('_F'):
        str_x = '_'.join(x_name.split('_')[:-1]) + '_MEAS'
    elif x_name.endswith('_F_MDS'):
        str_x = x_name.replace('_F_MDS','_MEAS')
    else:
        str_x = x_name + '_MEAS'

    axes_gs.set_xlabel('{l} (HH)'.format(l=str_x))

    # regression and correlation need at least 2 valid paired values: when there are
    # none (e.g. QC flag equal to -9999 everywhere) the plot is created empty and
    # reports the reason on the plot itself instead of stopping the pipeline
    if mask.sum() < 2:
        if qc_messages:
            error_msg = '\n'.join(qc_messages)
        else:
            error_msg = "no valid paired values in %s and %s (%d valid)" % (x_name, y_name, mask.sum())
        log.warning("slope plot '%s' vs '%s' not computed: %s" % (x_name, y_name, error_msg))
        axes_gs.text(0.5, 0.5, '\n'.join(textwrap.fill(line, 45) for line in error_msg.split('\n')),
                     transform=axes_gs.transAxes, ha='center', va='center', fontsize=7, color='red')
        axes_gs.set_title('regression not computed: no valid data')
        axes_gs.set_xticks([])
        axes_gs.set_yticks([])
        return axes_gs

    # linear regression
    m, q = numpy.polyfit(x[mask], y[mask], 1)
    # correlation
    r, p_value = stats.pearsonr(x[mask], y[mask])

    if p_value < 0.001:
        p_str = "***"
    elif p_value < 0.01:
        p_str = "**"
    elif p_value < 0.05:
        p_str = "*"
    else:
        p_str = "n.s."  # Not Significant

    # Scatter plot 
    axes_gs.scatter(x, y, color="grey", alpha=1)
    # Linear regression line
    axes_gs.plot(x, m * x + q, color='red', linewidth=2)
    axes_gs.set_title('r = %+.2f%s; y = %+.2f * x %+.2f' % (r,p_str,m,q))
    
    lims = [
        numpy.min([axes_gs.get_xlim(), axes_gs.get_ylim()]), 
        numpy.max([axes_gs.get_xlim(), axes_gs.get_ylim()]), 
    ]
    #1:1 line
    axes_gs.plot(lims, lims, color='black', linestyle='--', linewidth=1.5)

    axes_gs.set_xlim(lims)
    axes_gs.set_ylim(lims)
    #axes_gs.set_aspect(1.0)
    axes_gs.set_aspect('equal', adjustable='datalim')
    
    if x_name == 'P_F':
        # Get the position of the main axis on the figure
        pos = axes_gs.get_position()

        # Compute the coordinates relative to the main axis
        left = pos.x0 + pos.width * 0.78 #0.45
        bottom = pos.y0 + pos.height * 0.70 #0.45
        width = pos.width * 0.18 # 0.18
        height = pos.height * 0.28 # 0.18

        # Add the inset through the Figure object
        ax_inset = axes_gs.figure.add_axes([left, bottom, width, height])

        # Compute the sums
        sum_x = numpy.sum(x[mask])
        sum_y = numpy.sum(y[mask])

        # Create the bar plot
        categories = [x_name, y_name]
        values = [sum_x, sum_y]

        ax_inset.bar(categories, values, color=['#1f77b4', '#ff7f0e'], width=0.5)

        #ax_inset.set_title("Zoom (x: 2-4)", fontsize=9)
        #ax_inset.grid(True, linestyle=':')

        """fig, ax = plt.subplots(figsize=(8, 5))

        # Main plot
        x = numpy.linspace(0, 5, 100)
        ax.plot(x, x**2, label='x^2')
        ax.set_title("Main Plot")

        # Inset position relative to the FIGURE: [left, bottom, width, height]
        # E.g.: 20% from the left, 50% from the bottom, 30% width, 30% height
        ax_inset = fig.add_axes([0.2, 0.5, 0.3, 0.3])

        # Plot Inset
        ax_inset.plot(x, numpy.exp(x), color='green')
        ax_inset.set_title("Inset Plot (Exp)", fontsize=9)
        """
    return axes_gs
    
def plot_nee_unc(hh, dd, ww, mm, yy, title='', width=10, height=25, filename='nee.png', show=False, y_label=''):
    figure = pyplot.figure()
    figure.text(.5, .97, title, horizontalalignment='center', fontsize='x-large')
    figure.set_figwidth(width)
    figure.set_figheight(height)
#         figure.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.98, wspace=None, hspace=None)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(50, 1)
    gs.update(left=0.10, right=0.96, hspace=0.08, top=0.94, bottom=0.00)

    # HH
    log.debug("Plotting HH for '{f}'".format(f=filename))
    if hh: xmin, xmax = hh['ts'][0], hh['ts'][-1]
    else: xmin, xmax = None, None
    hh_axis = pyplot.subplot(gs[0:8, 0])
    hh_axis.set_ylabel('{l} (HH)'.format(l=y_label))
#    hh_axis.get_xaxis().set_ticks([])
    hh_axis.get_xaxis().tick_top()
    hh_axis.set_xlim([xmin, xmax])
    hh_axis_qc = pyplot.subplot(gs[8, 0])
    hh_axis_qc.set_ylabel('QC')
#    hh_axis_qc.get_xaxis().set_ticks([])
    hh_axis_qc.get_yaxis().set_ticks([])
    hh_axis_qc.set_xlim([xmin, xmax])
    hh_axis_empty = pyplot.subplot(gs[9, 0])
    hh_axis_empty.set_axis_off()
    if hh:
        ts = hh['ts']
        lines = hh['lines']
        ranges = hh['ranges']
        qc = hh['qc']
        for r in ranges:
            hh_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        for l in lines:
            hh_axis.plot_date(ts, l['data'], linestyle='', linewidth=1.5, marker='.', markersize=1, color=l['color'], alpha=r['alpha'], label=l['label'])
        if hh.has_key('ranges2'):
            ranges = hh['ranges2']
            for r in ranges:
                hh_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        if hh.has_key('lines2'):
            lines = hh['lines2']
            for l in lines:
                hh_axis.plot_date(ts, l['data'], linestyle='', linewidth=1.5, marker='.', markersize=1, color=l['color'], alpha=r['alpha'], label=l['label'])
        hh_axis.legend(loc='best', prop={'size':8})
        if qc:
            zeros = numpy.zeros(len(ts), dtype='f8')
            hh_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            hh_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        hh_axis_qc.set_ylim([0.0, 1.0])

    # DD
    log.debug("Plotting DD for '{f}'".format(f=filename))
    if dd: xmin, xmax = dd['ts'][0], dd['ts'][-1]
    else: xmin, xmax = None, None
    dd_axis = pyplot.subplot(gs[10:18, 0])
    dd_axis.set_ylabel('{l} (DD)'.format(l=y_label))
    dd_axis.get_xaxis().set_ticks([])
    dd_axis.set_xlim([xmin, xmax])
    dd_axis_qc = pyplot.subplot(gs[18, 0])
    dd_axis_qc.set_ylabel('QC')
#    dd_axis_qc.get_xaxis().set_ticks([])
    dd_axis_qc.get_yaxis().set_ticks([])
    dd_axis_qc.set_xlim([xmin, xmax])
    dd_axis_empty = pyplot.subplot(gs[19, 0])
    dd_axis_empty.set_axis_off()
    if dd:
        ts = dd['ts']
        lines = dd['lines']
        ranges = dd['ranges']
        qc = dd['qc']
        for r in ranges:
            dd_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        for l in lines:
            dd_axis.plot_date(ts, l['data'], linestyle='', linewidth=1.5, marker='.', markersize=2, color=l['color'], alpha=r['alpha'], label=l['label'])
        if dd.has_key('ranges2'):
            ranges = dd['ranges2']
            for r in ranges:
                dd_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        if dd.has_key('lines2'):
            lines = dd['lines2']
            for l in lines:
                dd_axis.plot_date(ts, l['data'], linestyle='', linewidth=1.5, marker='.', markersize=2, color=l['color'], alpha=r['alpha'], label=l['label'])
        dd_axis.legend(loc='best', prop={'size':8})
        if qc:
            zeros = numpy.zeros(len(ts), dtype='f8')
            dd_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            dd_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        dd_axis_qc.set_ylim([0.0, 1.0])

    # WW
    log.debug("Plotting WW for '{f}'".format(f=filename))
    if ww: xmin, xmax = ww['ts'][0], ww['ts'][-1]
    else: xmin, xmax = None, None
    ww_axis = pyplot.subplot(gs[20:28, 0])
    ww_axis.set_ylabel('{l} (WW)'.format(l=y_label))
    ww_axis.get_xaxis().set_ticks([])
    ww_axis.set_xlim([xmin, xmax])
    ww_axis_qc = pyplot.subplot(gs[28, 0])
    ww_axis_qc.set_ylabel('QC')
#    ww_axis_qc.get_xaxis().set_ticks([])
    ww_axis_qc.get_yaxis().set_ticks([])
    ww_axis_qc.set_xlim([xmin, xmax])
    ww_axis_empty = pyplot.subplot(gs[29, 0])
    ww_axis_empty.set_axis_off()
    if ww:
        ts = ww['ts']
        lines = ww['lines']
        ranges = ww['ranges']
        qc = ww['qc']
        for r in ranges:
            ww_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        for l in lines:
            ww_axis.plot_date(ts, l['data'], linestyle='-', linewidth=1.5, marker='', markersize=2, color=l['color'], alpha=r['alpha'], label=l['label'])
        if ww.has_key('ranges2'):
            ranges = ww['ranges2']
            for r in ranges:
                ww_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        if ww.has_key('lines2'):
            lines = ww['lines2']
            for l in lines:
                ww_axis.plot_date(ts, l['data'], linestyle='-', linewidth=1.5, marker='', markersize=2, color=l['color'], alpha=r['alpha'], label=l['label'])
        ww_axis.legend(loc='best', prop={'size':8})
        if qc:
            zeros = numpy.zeros(len(ts), dtype='f8')
            ww_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            ww_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        ww_axis_qc.set_ylim([0.0, 1.0])

    # MM
    log.debug("Plotting MM for '{f}'".format(f=filename))
    if mm: xmin, xmax = mm['ts'][0], mm['ts'][-1]
    else: xmin, xmax = None, None
    mm_axis = pyplot.subplot(gs[30:38, 0])
    mm_axis.set_ylabel('{l} (MM)'.format(l=y_label))
    mm_axis.get_xaxis().set_ticks([])
    mm_axis.set_xlim([xmin, xmax])
    mm_axis_qc = pyplot.subplot(gs[38, 0])
    mm_axis_qc.set_ylabel('QC')
#    mm_axis_qc.get_xaxis().set_ticks([])
    mm_axis_qc.get_yaxis().set_ticks([])
    mm_axis_qc.set_xlim([xmin, xmax])
    mm_axis_empty = pyplot.subplot(gs[39, 0])
    mm_axis_empty.set_axis_off()
    if mm:
        ts = mm['ts']
        lines = mm['lines']
        ranges = mm['ranges']
        qc = mm['qc']
        for r in ranges:
            mm_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        for l in lines:
            mm_axis.plot_date(ts, l['data'], linestyle='-', linewidth=1.5, marker='', markersize=4, color=l['color'], alpha=r['alpha'], label=l['label'])
        if mm.has_key('ranges2'):
            ranges = mm['ranges2']
            for r in ranges:
                mm_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        if mm.has_key('lines2'):
            lines = mm['lines2']
            for l in lines:
                mm_axis.plot_date(ts, l['data'], linestyle='-', linewidth=1.5, marker='', markersize=4, color=l['color'], alpha=r['alpha'], label=l['label'])
        mm_axis.legend(loc='best', prop={'size':8})
        if qc:
            zeros = numpy.zeros(len(ts), dtype='f8')
            mm_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            mm_axis_qc.bar(left=ts, height=qc['data'], width=3000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        mm_axis_qc.set_ylim([0.0, 1.0])

    # YY
    log.debug("Plotting YY for '{f}'".format(f=filename))
    if yy: xmin, xmax = yy['ts'][0], yy['ts'][-1]
    else: xmin, xmax = None, None
    yy_axis = pyplot.subplot(gs[40:48, 0])
    yy_axis.set_ylabel('{l} (YY)'.format(l=y_label))
    yy_axis.get_xaxis().set_ticks([])
    yy_axis.set_xlim([xmin, xmax])
    yy_axis_qc = pyplot.subplot(gs[48, 0])
    yy_axis_qc.set_ylabel('QC')
    yy_axis_qc.set_xlim([xmin, xmax])
#    yy_axis_qc.get_xaxis().set_ticks([])
    yy_axis_qc.get_xaxis().set_major_locator(matplotlib.dates.YearLocator())
    yy_axis_qc.get_xaxis().set_major_formatter(matplotlib.dates.DateFormatter('%Y'))
    yy_axis_qc.get_yaxis().set_ticks([])
    yy_axis_empty = pyplot.subplot(gs[49, 0])
    yy_axis_empty.set_axis_off()
    if yy:
        ts = yy['ts']
        lines = yy['lines']
        ranges = yy['ranges']
        qc = yy['qc']
        for r in ranges:
            yy_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        for l in lines:
            yy_axis.plot_date(ts, l['data'], linestyle='-', linewidth=1.5, marker='', markersize=4, color=l['color'], alpha=r['alpha'], label=l['label'])
        if yy.has_key('ranges2'):
            ranges = yy['ranges2']
            for r in ranges:
                yy_axis.fill_between(ts, r['data1'], r['data2'], color=r['color'], facecolor=r['color'], edgecolor=r['color'], alpha=r['alpha'], label=r['label'])
        if yy.has_key('lines2'):
            lines = yy['lines2']
            for l in lines:
                yy_axis.plot_date(ts, l['data'], linestyle='-', linewidth=1.5, marker='', markersize=4, color=l['color'], alpha=r['alpha'], label=l['label'])
        yy_axis.legend(loc='best', prop={'size':8})
        if qc:
            zeros = numpy.zeros(len(ts), dtype='f8')
            yy_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            yy_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        yy_axis_qc.set_ylim([0.0, 1.0])

    if filename:
        canvas.print_figure(filename, dpi=DPI)
        log.info("Plot created: '{f}'".format(f=filename))

    if show:
        pyplot.show()

    pyplot.close(figure)

def plot_meteo_unc(hh, dd, ww, mm, yy, title='', width=10, height=25, filename='nee.png', show=False, y_label=''):
    # plot METEO variables as FLUX plot stype
    figure = pyplot.figure()
    figure.text(.5, .97, title, horizontalalignment='center', fontsize='x-large')
    figure.set_figwidth(width)
    figure.set_figheight(height)
#         figure.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.98, wspace=None, hspace=None)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(50, 1)
    gs.update(left=0.10, right=0.96, hspace=0.08, top=0.94, bottom=0.00)

    # HH
    log.debug("Plotting HH for '{f}'".format(f=filename))
    if hh: xmin, xmax = hh['ts'][0], hh['ts'][-1]
    else: xmin, xmax = None, None
    hh_axis = pyplot.subplot(gs[0:8, 0])
    hh_axis.set_ylabel('{l} (HH)'.format(l=y_label))
#    hh_axis.get_xaxis().set_ticks([])
    hh_axis.get_xaxis().tick_top()
    hh_axis.set_xlim([xmin, xmax])
    hh_axis_qc = pyplot.subplot(gs[8, 0])
    hh_axis_qc.set_ylabel('QC')
#    hh_axis_qc.get_xaxis().set_ticks([])
    #hh_axis_qc.get_yaxis().set_ticks([])
    hh_axis_qc.set_xlim([xmin, xmax])
    hh_axis_empty = pyplot.subplot(gs[9, 0])
    hh_axis_empty.set_axis_off()
    if hh:
        ts = hh['ts']
        lines = hh['lines']
        for l in lines:
            hh_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
        hh_axis.legend(loc='best', prop={'size':8})
        if "qc" in hh.keys():
            qc = hh['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            hh_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            hh_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        hh_axis_qc.set_ylim([0.0, 1.0])

    # DD
    log.debug("Plotting DD for '{f}'".format(f=filename))
    if dd: xmin, xmax = dd['ts'][0], dd['ts'][-1]
    else: xmin, xmax = None, None
    dd_axis = pyplot.subplot(gs[10:18, 0])
    dd_axis.set_ylabel('{l} (DD)'.format(l=y_label))
    dd_axis.get_xaxis().set_ticks([])
    dd_axis.set_xlim([xmin, xmax])
    dd_axis_qc = pyplot.subplot(gs[18, 0])
    dd_axis_qc.set_ylabel('QC')
#    dd_axis_qc.get_xaxis().set_ticks([])
    #dd_axis_qc.get_yaxis().set_ticks([])
    dd_axis_qc.set_xlim([xmin, xmax])
    dd_axis_empty = pyplot.subplot(gs[19, 0])
    dd_axis_empty.set_axis_off()
    if dd:
        ts = dd['ts']
        lines = dd['lines']
        for l in lines:
            dd_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l["markersize"], color=l['color'], label=l['label'])
        dd_axis.legend(loc='best', prop={'size':8})
        if "qc" in dd.keys():
            qc = dd['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            dd_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            dd_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        dd_axis_qc.set_ylim([0.0, 1.0])

    # WW
    log.debug("Plotting WW for '{f}'".format(f=filename))
    if ww: xmin, xmax = ww['ts'][0], ww['ts'][-1]
    else: xmin, xmax = None, None
    ww_axis = pyplot.subplot(gs[20:28, 0])
    ww_axis.set_ylabel('{l} (WW)'.format(l=y_label))
    ww_axis.get_xaxis().set_ticks([])
    ww_axis.set_xlim([xmin, xmax])
    ww_axis_qc = pyplot.subplot(gs[28, 0])
    ww_axis_qc.set_ylabel('QC')
#    ww_axis_qc.get_xaxis().set_ticks([])
    #ww_axis_qc.get_yaxis().set_ticks([])
    ww_axis_qc.set_xlim([xmin, xmax])
    ww_axis_empty = pyplot.subplot(gs[29, 0])
    ww_axis_empty.set_axis_off()
    if ww:
        ts = ww['ts']
        lines = ww['lines']
        for l in lines:
            ww_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l["markersize"], color=l['color'], label=l['label'])
        ww_axis.legend(loc='best', prop={'size':8})
        if "qc" in ww.keys():
            qc = ww['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            ww_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            ww_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        ww_axis_qc.set_ylim([0.0, 1.0])

    # MM
    log.debug("Plotting MM for '{f}'".format(f=filename))
    if mm: xmin, xmax = mm['ts'][0], mm['ts'][-1]
    else: xmin, xmax = None, None
    mm_axis = pyplot.subplot(gs[30:38, 0])
    mm_axis.set_ylabel('{l} (MM)'.format(l=y_label))
    mm_axis.get_xaxis().set_ticks([])
    mm_axis.set_xlim([xmin, xmax])
    mm_axis_qc = pyplot.subplot(gs[38, 0])
    mm_axis_qc.set_ylabel('QC')
#    mm_axis_qc.get_xaxis().set_ticks([])
    #mm_axis_qc.get_yaxis().set_ticks([])
    mm_axis_qc.set_xlim([xmin, xmax])
    mm_axis_empty = pyplot.subplot(gs[39, 0])
    mm_axis_empty.set_axis_off()
    if mm:
        ts = mm['ts']
        lines = mm['lines']
        for l in lines:
            mm_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l["markersize"], color=l['color'], label=l['label'])

        mm_axis.legend(loc='best', prop={'size':8})
        if "qc" in mm.keys():
            qc = mm['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            mm_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            mm_axis_qc.bar(left=ts, height=qc['data'], width=3000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        mm_axis_qc.set_ylim([0.0, 1.0])

    # YY
    log.debug("Plotting YY for '{f}'".format(f=filename))
    if yy: xmin, xmax = yy['ts'][0], yy['ts'][-1]
    else: xmin, xmax = None, None
    yy_axis = pyplot.subplot(gs[40:48, 0])
    yy_axis.set_ylabel('{l} (YY)'.format(l=y_label))
    yy_axis.get_xaxis().set_ticks([])
    yy_axis.set_xlim([xmin, xmax])
    yy_axis_qc = pyplot.subplot(gs[48, 0])
    yy_axis_qc.set_ylabel('QC')
    yy_axis_qc.set_xlim([xmin, xmax])
#    yy_axis_qc.get_xaxis().set_ticks([])
    yy_axis_qc.get_xaxis().set_major_locator(matplotlib.dates.YearLocator())
    yy_axis_qc.get_xaxis().set_major_formatter(matplotlib.dates.DateFormatter('%Y'))
    #yy_axis_qc.get_yaxis().set_ticks([])
    yy_axis_empty = pyplot.subplot(gs[49, 0])
    yy_axis_empty.set_axis_off()
    if yy:
        ts = yy['ts']
        lines = yy['lines']
        for l in lines:
            yy_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l["markersize"], color=l['color'], label=l['label'])

        yy_axis.legend(loc='best', prop={'size':8})
        if "qc" in yy.keys():
            qc = yy['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            yy_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            yy_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        yy_axis_qc.set_ylim([0.0, 1.0])

    if filename:
        canvas.print_figure(filename, dpi=DPI)
        log.info("Plot created: '{f}'".format(f=filename))

    if show:
        pyplot.show()

    pyplot.close(figure)


def plot_nee_uncHH(hh, dd, title='', width=10, height=25, filename='nee.png', show=False, y_label=''):
    # plot METEO variables HH and DD (_*hhdd.png)
    figure = pyplot.figure()
    figure.text(.5, .97, title, horizontalalignment='center', fontsize='x-large')
    figure.set_figwidth(width)
    figure.set_figheight(height)
#         figure.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.98, wspace=None, hspace=None)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(20, 1)
    gs.update(left=0.10, right=0.96, hspace=0.08, top=0.94, bottom=0.00)

    # HH
    log.debug("Plotting HH for '{f}'".format(f=filename))
    if hh: xmin, xmax = hh['ts'][0], hh['ts'][-1]
    else: xmin, xmax = None, None
    hh_axis = pyplot.subplot(gs[0:8, 0])
    hh_axis.set_ylabel('{l} (HH)'.format(l=y_label))
#    hh_axis.get_xaxis().set_ticks([])
    hh_axis.get_xaxis().tick_top()
    hh_axis.set_xlim([xmin, xmax])
    hh_axis_qc = pyplot.subplot(gs[8, 0])
    hh_axis_qc.set_ylabel('QC')
#    hh_axis_qc.get_xaxis().set_ticks([])
    #hh_axis_qc.get_yaxis().set_ticks([])
    hh_axis_qc.set_xlim([xmin, xmax])
    hh_axis_empty = pyplot.subplot(gs[9, 0])
    hh_axis_empty.set_axis_off()
    if hh:
        ts = hh['ts']
        lines = hh['lines']
        for l in lines:
            hh_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
        hh_axis.legend(loc='best', prop={'size':8})
        if "qc" in hh.keys():
            qc = hh['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            hh_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            hh_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        hh_axis_qc.set_ylim([0.0, 1.0])

    # DD
    log.debug("Plotting DD for '{f}'".format(f=filename))
    if dd: xmin, xmax = dd['ts'][0], dd['ts'][-1]
    else: xmin, xmax = None, None
    dd_axis = pyplot.subplot(gs[10:18, 0])
    dd_axis.set_ylabel('{l} (DD)'.format(l=y_label))
    dd_axis.get_xaxis().set_ticks([])
    dd_axis.set_xlim([xmin, xmax])
    dd_axis_qc = pyplot.subplot(gs[18, 0])
    dd_axis_qc.set_ylabel('QC')
#    dd_axis_qc.get_xaxis().set_ticks([])
    #dd_axis_qc.get_yaxis().set_ticks([])
    dd_axis_qc.set_xlim([xmin, xmax])
    dd_axis_empty = pyplot.subplot(gs[19, 0])
    dd_axis_empty.set_axis_off()
    if dd:
        ts = dd['ts']
        lines = dd['lines']
        for l in lines:
            dd_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l["markersize"], color=l['color'], label=l['label'])
        dd_axis.legend(loc='best', prop={'size':8})
        if "qc" in dd.keys():
            qc = dd['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            dd_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            dd_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        dd_axis_qc.set_ylim([0.0, 1.0])
    
    if filename:
        canvas.print_figure(filename, dpi=DPI)
        log.info("Plot created: '{f}'".format(f=filename))

    if show:
        pyplot.show()

    pyplot.close(figure)

def plot_nee_uncREF(hh, dd, hh2, dd2, title='', width=10, height=25, filename='nee.png', show=False, y_label=''):
    # plot METEO variables F vs ERA and F vs MDS (_*hhdd_ref.png)
    # hh:  use *_MDS_QC as var_name_mds_qc
    # hh2: use *_F_QC as var_name_mds_qc
    # dd:  use *_MDS_QC as var_name_mds_qc
    # dd2: use *_F_QC as var_name_mds_qc
           
    figure = pyplot.figure()
    figure.text(.5, .97, title, horizontalalignment='center', fontsize='x-large')
    figure.set_figwidth(width)
    figure.set_figheight(height)
#         figure.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.98, wspace=None, hspace=None)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(40, 1)
    gs.update(left=0.10, right=0.96, hspace=0.08, top=0.94, bottom=0.00)

    # HH F vs MDS 
    log.debug("Plotting HH for '{f}'".format(f=filename))
    to_skip  = '_ERA'
    hh_axis = pyplot.subplot(gs[0:8, 0])
    hh_axis_qc = pyplot.subplot(gs[8, 0])
    hh_axis_empty = pyplot.subplot(gs[9, 0])
    if hh: xmin, xmax = hh['ts'][0], hh['ts'][-1]
    else: xmin, xmax = None, None
    hh_axis.set_ylabel('{l} (HH)'.format(l=y_label))
#    hh_axis.get_xaxis().set_ticks([])
    hh_axis.get_xaxis().tick_top()
    hh_axis.set_xlim([xmin, xmax])
    
    hh_axis_qc.set_ylabel('QC')
#    hh_axis_qc.get_xaxis().set_ticks([])
    #hh_axis_qc.get_yaxis().set_ticks([])
    hh_axis_qc.set_xlim([xmin, xmax])
    hh_axis_empty.set_axis_off()
    if hh:
        ts = hh['ts']
        lines = hh['lines']
        for l in lines:
            if l['label'].endswith(to_skip):
                continue
            hh_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
        hh_axis.legend(loc='best', prop={'size':8})
        if "qc" in hh.keys():
            qc = hh['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            hh_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            hh_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        hh_axis_qc.set_ylim([0.0, 1.0])
    # HH F vs ERA
    to_skip  = '_MDS'
    hh_axis1 = pyplot.subplot(gs[10:18, 0])
    hh_axis1_qc = pyplot.subplot(gs[18, 0])
    hh_axis1_empty = pyplot.subplot(gs[19, 0])
    if hh2: xmin, xmax = hh2['ts'][0], hh2['ts'][-1]
    else: xmin, xmax = None, None
    hh_axis1.set_ylabel('{l} (HH)'.format(l=y_label))
#    hh_axis1.get_xaxis().set_ticks([])
    hh_axis1.get_xaxis().tick_top()
    hh_axis1.set_xlim([xmin, xmax])
    
    hh_axis1_qc.set_ylabel('QC')
#    hh_axis1_qc.get_xaxis().set_ticks([])
    #hh_axis1_qc.get_yaxis().set_ticks([])
    hh_axis1_qc.set_xlim([xmin, xmax])
    hh_axis1_empty.set_axis_off()
    if hh2:
        ts = hh2['ts']
        lines = hh2['lines']
        for l in lines:
            if l['label'].endswith(to_skip):
                continue
            hh_axis1.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
        hh_axis1.legend(loc='best', prop={'size':8})
        if "qc" in hh2.keys():
            qc = hh2['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            hh_axis1_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            hh_axis1_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        hh_axis1_qc.set_ylim([0.0, 1.0])

    # DD F vs MDS 
    log.debug("Plotting DD for '{f}'".format(f=filename))
    to_skip  = '_ERA'
    dd_axis = pyplot.subplot(gs[20:28, 0])
    dd_axis_qc = pyplot.subplot(gs[28, 0])
    dd_axis_empty = pyplot.subplot(gs[29, 0])
    if dd: xmin, xmax = dd['ts'][0], dd['ts'][-1]
    else: xmin, xmax = None, None
    dd_axis.set_ylabel('{l} (DD)'.format(l=y_label))
#    dd_axis.get_xaxis().set_ticks([])
    dd_axis.get_xaxis().tick_top()
    dd_axis.set_xlim([xmin, xmax])
    
    dd_axis_qc.set_ylabel('QC')
#    dd_axis_qc.get_xaxis().set_ticks([])
    #dd_axis_qc.get_yaxis().set_ticks([])
    dd_axis_qc.set_xlim([xmin, xmax])
    dd_axis_empty.set_axis_off()
    if dd:
        ts = dd['ts']
        lines = dd['lines']
        for l in lines:
            if l['label'].endswith(to_skip):
                continue
            dd_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
        dd_axis.legend(loc='best', prop={'size':8})
        if "qc" in dd.keys():
            qc = dd['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            dd_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            dd_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        dd_axis_qc.set_ylim([0.0, 1.0])
    # DD F vs ERA
    to_skip  = '_MDS'
    dd_axis1 = pyplot.subplot(gs[30:38, 0])
    dd_axis1_qc = pyplot.subplot(gs[38, 0])
    dd_axis1_empty = pyplot.subplot(gs[39, 0])
    if dd2: xmin, xmax = dd2['ts'][0], dd2['ts'][-1]
    else: xmin, xmax = None, None
    dd_axis1.set_ylabel('{l} (DD)'.format(l=y_label))
#    dd_axis1.get_xaxis().set_ticks([])
    dd_axis1.get_xaxis().tick_top()
    dd_axis1.set_xlim([xmin, xmax])
    
    dd_axis1_qc.set_ylabel('QC')
#    dd_axis1_qc.get_xaxis().set_ticks([])
    #dd_axis1_qc.get_yaxis().set_ticks([])
    dd_axis1_qc.set_xlim([xmin, xmax])
    dd_axis1_empty.set_axis_off()
    if dd2:
        ts = dd2['ts']
        lines = dd2['lines']
        for l in lines:
            if l['label'].endswith(to_skip):
                continue
            dd_axis1.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
        dd_axis1.legend(loc='best', prop={'size':8})
        if "qc" in dd2.keys():
            qc = dd2['qc']
            zeros = numpy.zeros(len(ts), dtype='f8')
            dd_axis1_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
#            dd_axis1_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
        dd_axis1_qc.set_ylim([0.0, 1.0])

    if filename:
        canvas.print_figure(filename, dpi=DPI)
        log.info("Plot created: '{f}'".format(f=filename))

    if show:
        pyplot.show()

    pyplot.close(figure)

def plot_slopes(dict_slope, width=10, height=25, filename='nee.png', show=False):
    # plot slope METEO variables *_F_MDS vs *_ERA and F vs MDS (*_slope.png)
           
    figure = pyplot.figure()
    figure.text(.5, .97, 'Slope Meteo era', horizontalalignment='center', fontsize='x-large')
    figure.set_figwidth(width)
    figure.set_figheight(height)
#         figure.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.98, wspace=None, hspace=None)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(39, 2)
    gs.update(left=0.10, right=0.96, hspace=0.08, top=0.94, bottom=0.00)
    
    """
    TA_F_MDS  TA_F_MDS_QC  TA_ERA  
    SW_IN_F_MDS  SW_IN_F_MDS_QC  SW_IN_ERA
    LW_IN_F_MDS  LW_IN_F_MDS_QC  LW_IN_ERA
    VPD_F_MDS  VPD_F_MDS_QC  VPD_ERA  VPD_F  VPD_F_QC    
    
    LW_IN_JSB     LW_IN_JSB_QC  LW_IN_JSB_ERA
    PA  PA_ERA  PA_F  PA_F_QC    
    P  P_ERA  P_F  P_F_QC    
    WS  WS_ERA  WS_F  WS_F_QC    
    """

    plot_step = 10
    subplot3 = 0
    subplot3_1 = 1
    
    subplot1 = 0
    subplot2 = 8
    
    vname = 'TA'
    ta_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3])
    ta_axes = scatterRegrPlot(axes_gs = ta_axes, dict_v = dict_slope[vname],x_name='%s_F_MDS' % vname,x_name_qc='%s_F_MDS_QC' % vname,y_name='%s_ERA' % vname)
    vname = 'SW_IN'
    swin_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3_1])
    swin_axes = scatterRegrPlot(axes_gs = swin_axes, dict_v = dict_slope[vname],x_name='%s_F_MDS' % vname,x_name_qc='%s_F_MDS_QC' % vname,y_name='%s_ERA' % vname)

    subplot1 = subplot1 + plot_step
    subplot2 = subplot2 + plot_step
    vname = 'LW_IN'
    lwin_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3])
    lwin_axes = scatterRegrPlot(axes_gs = lwin_axes, dict_v = dict_slope[vname],x_name='%s_F_MDS' % vname,x_name_qc='%s_F_MDS_QC' % vname,y_name='%s_ERA' % vname)
    vname = 'VPD'
    vpd_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3_1])
    vpd_axes = scatterRegrPlot(axes_gs = vpd_axes, dict_v = dict_slope[vname],x_name='%s_F_MDS' % vname,x_name_qc='%s_F_MDS_QC' % vname,y_name='%s_ERA' % vname)

    subplot1 = subplot1 + plot_step
    subplot2 = subplot2 + plot_step
    vname = 'LW_IN_JSB'
    lwin_jsb_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3])
    lwin_jsb_axes = scatterRegrPlot(axes_gs = lwin_jsb_axes, dict_v = dict_slope[vname],x_name=vname,x_name_qc='%s_QC' % vname,y_name='%s_ERA' % vname)
    vname = 'PA'
    pa_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3_1])
    pa_axes = scatterRegrPlot(axes_gs = pa_axes, dict_v = dict_slope[vname],x_name='%s_F' % vname,x_name_qc='%s_F_QC' % vname,y_name='%s_ERA' % vname)

    subplot1 = subplot1 + plot_step
    subplot2 = subplot2 + plot_step
    vname = 'P'
    p_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3])
    p_axes = scatterRegrPlot(axes_gs = p_axes, dict_v = dict_slope[vname],x_name='%s_F' % vname,x_name_qc='%s_F_QC' % vname,y_name='%s_ERA' % vname)
    vname = 'WS'
    ws_axes = pyplot.subplot(gs[subplot1:subplot2, subplot3_1])
    ws_axes = scatterRegrPlot(axes_gs = ws_axes, dict_v = dict_slope[vname],x_name='%s_F' % vname,x_name_qc='%s_F_QC' % vname,y_name='%s_ERA' % vname)
    
    if filename:
        canvas.print_figure(filename, dpi=DPI)
        log.info("Plot created: '{f}'".format(f=filename))

    if show:
        pyplot.show()

    pyplot.close(figure)

    
"""
plot_slopes(hh=dict_slope, 
           title="{s} - {zz}".format(s=siteid,zz=var_name_main),
            y_label=var_name_main,
            filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='slopes', fy=first_year, ly=last_year, vd=version_data, vp=version_processing).replace('.png','_slopes.png'),
            show=False)

def plot_slopes(hh_dict, width=10, height=25, filename='nee.png', show=False):
    figure = pyplot.figure()
    figure.text(.5, .97, title, horizontalalignment='center', fontsize='x-large')
    figure.set_figwidth(width)
    figure.set_figheight(height)
#         figure.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.98, wspace=None, hspace=None)
    canvas = FigureCanvas(figure)

    gs = gridspec.GridSpec(20, 1)
    gs.update(left=0.10, right=0.96, hspace=0.08, top=0.94, bottom=0.00)

    # HH  REF and MDS (skip _F)
    log.debug("Plotting HH for '{f}'".format(f=filename))
    for noV in ['_ERA','_MDS']:
        if hh: xmin, xmax = hh['ts'][0], hh['ts'][-1]
        else: xmin, xmax = None, None
        if noV == '_ERA':
            hh_axis = pyplot.subplot(gs[0:8, 0])
        if noV == '_MDS':
            hh_axis = pyplot.subplot(gs[10:18, 0])
        hh_axis.set_ylabel('{l} (HH)'.format(l=y_label))
    #    hh_axis.get_xaxis().set_ticks([])
        hh_axis.get_xaxis().tick_top()
        hh_axis.set_xlim([xmin, xmax])
        hh_axis_qc = pyplot.subplot(gs[8, 0])
        hh_axis_qc.set_ylabel('QC')
    #    hh_axis_qc.get_xaxis().set_ticks([])
        #hh_axis_qc.get_yaxis().set_ticks([])
        hh_axis_qc.set_xlim([xmin, xmax])
        if noV == '_ERA':
            hh_axis_empty = pyplot.subplot(gs[9, 0])
        if noV == '_MDS':
            hh_axis_empty = pyplot.subplot(gs[19, 0])

        hh_axis_empty.set_axis_off()
        if hh:
            #
            ts = hh['ts']
            lines = hh['lines']
            for l in lines:
                if l['label'].endswith(noV):
                    continue
                hh_axis.plot_date(ts, l['data'], linestyle=l['linestyle'], linewidth=l['linewidth'], marker=l["marker"], markersize=l['markersize'], color=l['color'], label=l['label'])
            hh_axis.legend(loc='best', prop={'size':8})
            if "qc" in hh.keys():
                qc = hh['qc']
                zeros = numpy.zeros(len(ts), dtype='f8')
                hh_axis_qc.fill_between(ts, zeros, qc['data'], color=qc['color'], facecolor=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'], label=qc['label'])
    #            hh_axis_qc.bar(left=ts, height=qc['data'], width=4000.0 / len(qc['data']), align='center', color=qc['color'], edgecolor=qc['color'], alpha=qc['alpha'])
            hh_axis_qc.set_ylim([0.0, 1.0])

    if filename:
        canvas.print_figure(filename, dpi=DPI)
        log.debug("Saved '{f}'".format(f=filename))

    if show:
        pyplot.show()

    pyplot.close(figure)
"""
def gen_site_plots(siteid, sitedir, version_data, version_processing, pipeline=None):
    log.info("Generation of plots for site {s} started".format(s=siteid))

    if pipeline is None:
        prodfile_template = PRODFILE_TEMPLATE
        prodfile_figure_template = PRODFILE_FIGURE_TEMPLATE
        prodfile_years_template = PRODFILE_YEARS_TEMPLATE
        (nt_skip, dt_skip) = False, False
    else:
        prodfile_template = pipeline.prodfile_template
        prodfile_figure_template = pipeline.prodfile_figure_template
        prodfile_years_template = pipeline.prodfile_years_template
        (nt_skip, dt_skip) = (pipeline.nt_skip, pipeline.dt_skip)

    first_year, last_year = load_years(siteid=siteid, sitedir=sitedir, version_data=version_data, version_processing=version_processing, prodfile_years_template=prodfile_years_template)
    year_range = range(int(first_year), int(last_year) + 1)

    hh_filename = prodfile_template.format(s=siteid, sd=sitedir, g=FULLSET_STR, r='HH', fy=first_year, ly=last_year, vd=version_data, vp=version_processing)
    if not os.path.isfile(hh_filename):
        hh_filename = prodfile_template.format(s=siteid, sd=sitedir, g=FULLSET_STR, r='HR', fy=first_year, ly=last_year, vd=version_data, vp=version_processing)
        if not os.path.isfile(hh_filename):
            raise ONEFluxError("{s}: data file not found: {f}".format(s=siteid, f=hh_filename))
    dd_filename = prodfile_template.format(s=siteid, sd=sitedir, g=FULLSET_STR, r='DD', fy=first_year, ly=last_year, vd=version_data, vp=version_processing)
    if not os.path.isfile(dd_filename):
        raise ONEFluxError("{s}: data file not found: {f}".format(s=siteid, f=dd_filename))
    ww_filename = prodfile_template.format(s=siteid, sd=sitedir, g=FULLSET_STR, r='WW', fy=first_year, ly=last_year, vd=version_data, vp=version_processing)
    if not os.path.isfile(ww_filename):
        raise ONEFluxError("{s}: data file not found: {f}".format(s=siteid, f=ww_filename))
    mm_filename = prodfile_template.format(s=siteid, sd=sitedir, g=FULLSET_STR, r='MM', fy=first_year, ly=last_year, vd=version_data, vp=version_processing)
    if not os.path.isfile(mm_filename):
        raise ONEFluxError("{s}: data file not found: {f}".format(s=siteid, f=mm_filename))
    yy_filename = prodfile_template.format(s=siteid, sd=sitedir, g=FULLSET_STR, r='YY', fy=first_year, ly=last_year, vd=version_data, vp=version_processing)
    if not os.path.isfile(yy_filename):
        raise ONEFluxError("{s}: data file not found: {f}".format(s=siteid, f=yy_filename))

#    ### subject to bug caused by sites with first site year removed
#    ### (CUT USTAR file cannot be located, first year is not the same as year on first file of data)
#    ### see code for fixing first_year before calls to load_ustar_cut and load_ustar_vut
#    ### on file fpp.execution.aux_info_files
#    ustar_cut = load_ustar_cut(siteid=siteid, sitedir=sitedir, first_year=first_year, last_year=last_year)
#    ustar_vut = load_ustar_vut(siteid=siteid, sitedir=sitedir, year_range=year_range)

    hh_data = load_data_file(filename=hh_filename, resolution='hh')
    hh_timestamps = [datetime.strptime(e, "%Y%m%d%H%M") for e in hh_data['TIMESTAMP_END']]
#    print 'HH', hh_timestamps[0], hh_timestamps[1], hh_timestamps[-2], hh_timestamps[-1]

    dd_data = load_data_file(filename=dd_filename, resolution='dd')
    dd_timestamps = [datetime.strptime(e, "%Y%m%d") for e in dd_data['TIMESTAMP']]
#    print 'DD:', dd_timestamps[0], dd_timestamps[1], dd_timestamps[-2], dd_timestamps[-1]

    ww_data = load_data_file(filename=ww_filename, resolution='ww')
    ww_timestamps = [datetime.strptime(e, "%Y%m%d") for e in ww_data['TIMESTAMP_END']]
#    print 'WW:', ww_timestamps[0], ww_timestamps[1], ww_timestamps[-2], ww_timestamps[-1]

    mm_data = load_data_file(filename=mm_filename, resolution='mm')
    mm_timestamps = [datetime.strptime(e, "%Y%m") for e in mm_data['TIMESTAMP']]
#    print 'MM:', mm_timestamps[0], mm_timestamps[1], mm_timestamps[-2], mm_timestamps[-1]

    yy_data = load_data_file(filename=yy_filename, resolution='yy')
    yy_timestamps = [datetime.strptime(e, "%Y") for e in yy_data['TIMESTAMP']]
#    print 'YY:', yy_timestamps[0], yy_timestamps[1], yy_timestamps[-2], yy_timestamps[-1]

    # if _VUT is part of name of any variable in hh_data then use VUT ustar threshold, else use _CUT
    if any('NEE_VUT' in var for var in hh_data.dtype.names):
        uvar = 'VUT'
    else:
        uvar = 'CUT'
    log.info("{s}: using USTAR threshold type: {u}".format(s=siteid, u=uvar))

    ### NEE
    hh = {'ts': hh_timestamps,
          'lines': [#{'label':'NEE_VUT_MEAN', 'data':hh_data['NEE_VUT_MEAN'], 'color':COLOR_MEAN, 'alpha':1},
                    #{'label':'NEE_VUT_U50', 'data':hh_data['NEE_VUT_USTAR50'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'NEE_{u}_REF'.format(u=uvar), 'data':hh_data['NEE_{u}_REF'.format(u=uvar)], 'color':COLOR_REF, 'alpha':1},
                    ],
          'ranges': [{'label':'NEE_{u}_05-95'.format(u=uvar), 'data1':hh_data['NEE_{u}_05'.format(u=uvar)], 'data2':hh_data['NEE_{u}_95'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_16-84'.format(u=uvar), 'data1':hh_data['NEE_{u}_16'.format(u=uvar)], 'data2':hh_data['NEE_{u}_84'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_25-75'.format(u=uvar), 'data1':hh_data['NEE_{u}_25'.format(u=uvar)], 'data2':hh_data['NEE_{u}_75'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     ],
          'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':hh_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
    }
#    hh = {}
    dd = {'ts': dd_timestamps,
          'lines': [#{'label':'NEE_VUT_MEAN', 'data':dd_data['NEE_VUT_MEAN'], 'color':COLOR_MEAN, 'alpha':1},
                    #{'label':'NEE_VUT_U50', 'data':dd_data['NEE_VUT_USTAR50'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'NEE_{u}_REF'.format(u=uvar), 'data':dd_data['NEE_{u}_REF'.format(u=uvar)], 'color':COLOR_REF, 'alpha':1},
                    ],
          'ranges': [{'label':'NEE_{u}_05-95'.format(u=uvar), 'data1':dd_data['NEE_{u}_05'.format(u=uvar)], 'data2':dd_data['NEE_{u}_95'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_16-84'.format(u=uvar), 'data1':dd_data['NEE_{u}_16'.format(u=uvar)], 'data2':dd_data['NEE_{u}_84'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_25-75'.format(u=uvar), 'data1':dd_data['NEE_{u}_25'.format(u=uvar)], 'data2':dd_data['NEE_{u}_75'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     ],
          'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':dd_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
    }
#    dd = {}
    ww = {'ts': ww_timestamps,
          'lines': [#{'label':'NEE_VUT_MEAN', 'data':ww_data['NEE_VUT_MEAN'], 'color':COLOR_MEAN, 'alpha':1},
                    #{'label':'NEE_VUT_U50', 'data':ww_data['NEE_VUT_USTAR50'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'NEE_{u}_REF'.format(u=uvar), 'data':ww_data['NEE_{u}_REF'.format(u=uvar)], 'color':COLOR_REF, 'alpha':1},
                    ],
          'ranges': [{'label':'NEE_{u}_05-95'.format(u=uvar), 'data1':ww_data['NEE_{u}_05'.format(u=uvar)], 'data2':ww_data['NEE_{u}_95'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_16-84'.format(u=uvar), 'data1':ww_data['NEE_{u}_16'.format(u=uvar)], 'data2':ww_data['NEE_{u}_84'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_25-75'.format(u=uvar), 'data1':ww_data['NEE_{u}_25'.format(u=uvar)], 'data2':ww_data['NEE_{u}_75'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     ],
          'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':ww_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
    }
#    ww = {}
    mm = {'ts': mm_timestamps,
          'lines': [{'label':'NEE_{u}_MEAN'.format(u=uvar), 'data':mm_data['NEE_{u}_MEAN'.format(u=uvar)], 'color':COLOR_MEAN, 'alpha':1},
                    {'label':'NEE_{u}_U50'.format(u=uvar), 'data':mm_data['NEE_{u}_USTAR50'.format(u=uvar)], 'color':COLOR_U50, 'alpha':1},
                    {'label':'NEE_{u}_REF'.format(u=uvar), 'data':mm_data['NEE_{u}_REF'.format(u=uvar)], 'color':COLOR_REF, 'alpha':1},
                    ],
          'ranges': [{'label':'NEE_{u}_05-95'.format(u=uvar), 'data1':mm_data['NEE_{u}_05'.format(u=uvar)], 'data2':mm_data['NEE_{u}_95'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_16-84'.format(u=uvar), 'data1':mm_data['NEE_{u}_16'.format(u=uvar)], 'data2':mm_data['NEE_{u}_84'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_25-75'.format(u=uvar), 'data1':mm_data['NEE_{u}_25'.format(u=uvar)], 'data2':mm_data['NEE_{u}_75'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     ],
          'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':mm_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
    }
    yy = {'ts': yy_timestamps,
          'lines': [{'label':'NEE_{u}_MEAN'.format(u=uvar), 'data':yy_data['NEE_{u}_MEAN'.format(u=uvar)], 'color':COLOR_MEAN, 'alpha':1},
                    {'label':'NEE_{u}_U50'.format(u=uvar), 'data':yy_data['NEE_{u}_USTAR50'.format(u=uvar)], 'color':COLOR_U50, 'alpha':1},
                    {'label':'NEE_{u}_REF'.format(u=uvar), 'data':yy_data['NEE_{u}_REF'.format(u=uvar)], 'color':COLOR_REF, 'alpha':1},
                    ],
          'ranges': [{'label':'NEE_{u}_05-95'.format(u=uvar), 'data1':yy_data['NEE_{u}_05'.format(u=uvar)], 'data2':yy_data['NEE_{u}_95'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_16-84'.format(u=uvar), 'data1':yy_data['NEE_{u}_16'.format(u=uvar)], 'data2':yy_data['NEE_{u}_84'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     {'label':'NEE_{u}_25-75'.format(u=uvar), 'data1':yy_data['NEE_{u}_25'.format(u=uvar)], 'data2':yy_data['NEE_{u}_75'.format(u=uvar)], 'color':COLOR_RNG, 'alpha':0.45},
                     ],
          'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':yy_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
    }

    plot_nee_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                 title="{s} - NEE".format(s=siteid),
                 y_label='NEE',
                 filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='NEE', fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                 show=False)


    ### RECO
    if nt_skip and dt_skip:
        pass
    else:
        hh = {'ts': hh_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':hh_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #hh['lines'].append({'label':'RECO_NT_VUT_U50', 'data':hh_data['RECO_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            hh['lines'].append({'label':'RECO_NT_{u}_REF'.format(u=uvar), 'data':hh_data['RECO_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            hh['ranges'].append({'label':'RECO_NT_{u}_05-95'.format(u=uvar), 'data1':hh_data['RECO_NT_{u}_05'.format(u=uvar)], 'data2':hh_data['RECO_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            hh['ranges'].append({'label':'RECO_NT_{u}_16-84'.format(u=uvar), 'data1':hh_data['RECO_NT_{u}_16'.format(u=uvar)], 'data2':hh_data['RECO_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            hh['ranges'].append({'label':'RECO_NT_{u}_25-75'.format(u=uvar), 'data1':hh_data['RECO_NT_{u}_25'.format(u=uvar)], 'data2':hh_data['RECO_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #hh['lines2'].append({'label':'RECO_DT_VUT_U50', 'data':hh_data['RECO_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            hh['lines2'].append({'label':'RECO_DT_{u}_REF'.format(u=uvar), 'data':hh_data['RECO_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            hh['ranges2'].append({'label':'RECO_DT_{u}_05-95'.format(u=uvar), 'data1':hh_data['RECO_DT_{u}_05'.format(u=uvar)], 'data2':hh_data['RECO_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            hh['ranges2'].append({'label':'RECO_DT_{u}_16-84'.format(u=uvar), 'data1':hh_data['RECO_DT_{u}_16'.format(u=uvar)], 'data2':hh_data['RECO_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            hh['ranges2'].append({'label':'RECO_DT_{u}_25-75'.format(u=uvar), 'data1':hh_data['RECO_DT_{u}_25'.format(u=uvar)], 'data2':hh_data['RECO_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        dd = {'ts': dd_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':dd_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #dd['lines'].append({'label':'RECO_NT_VUT_U50', 'data':dd_data['RECO_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            dd['lines'].append({'label':'RECO_NT_{u}_REF'.format(u=uvar), 'data':dd_data['RECO_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            dd['ranges'].append({'label':'RECO_NT_{u}_05-95'.format(u=uvar), 'data1':dd_data['RECO_NT_{u}_05'.format(u=uvar)], 'data2':dd_data['RECO_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            dd['ranges'].append({'label':'RECO_NT_{u}_16-84'.format(u=uvar), 'data1':dd_data['RECO_NT_{u}_16'.format(u=uvar)], 'data2':dd_data['RECO_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            dd['ranges'].append({'label':'RECO_NT_{u}_25-75'.format(u=uvar), 'data1':dd_data['RECO_NT_{u}_25'.format(u=uvar)], 'data2':dd_data['RECO_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #dd['lines2'].append({'label':'RECO_DT_VUT_U50', 'data':dd_data['RECO_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            dd['lines2'].append({'label':'RECO_DT_{u}_REF'.format(u=uvar), 'data':dd_data['RECO_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            dd['ranges2'].append({'label':'RECO_DT_{u}_05-95'.format(u=uvar), 'data1':dd_data['RECO_DT_{u}_05'.format(u=uvar)], 'data2':dd_data['RECO_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            dd['ranges2'].append({'label':'RECO_DT_{u}_16-84'.format(u=uvar), 'data1':dd_data['RECO_DT_{u}_16'.format(u=uvar)], 'data2':dd_data['RECO_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            dd['ranges2'].append({'label':'RECO_DT_{u}_25-75'.format(u=uvar), 'data1':dd_data['RECO_DT_{u}_25'.format(u=uvar)], 'data2':dd_data['RECO_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        ww = {'ts': ww_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':ww_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #ww['lines'].append({'label':'RECO_NT_VUT_U50', 'data':ww_data['RECO_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            ww['lines'].append({'label':'RECO_NT_{u}_REF'.format(u=uvar), 'data':ww_data['RECO_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            ww['ranges'].append({'label':'RECO_NT_{u}_05-95'.format(u=uvar), 'data1':ww_data['RECO_NT_{u}_05'.format(u=uvar)], 'data2':ww_data['RECO_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            ww['ranges'].append({'label':'RECO_NT_{u}_16-84'.format(u=uvar), 'data1':ww_data['RECO_NT_{u}_16'.format(u=uvar)], 'data2':ww_data['RECO_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            ww['ranges'].append({'label':'RECO_NT_{u}_25-75'.format(u=uvar), 'data1':ww_data['RECO_NT_{u}_25'.format(u=uvar)], 'data2':ww_data['RECO_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #ww['lines2'].append({'label':'RECO_DT_VUT_U50', 'data':ww_data['RECO_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            ww['lines2'].append({'label':'RECO_DT_{u}_REF'.format(u=uvar), 'data':ww_data['RECO_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            ww['ranges2'].append({'label':'RECO_DT_{u}_05-95'.format(u=uvar), 'data1':ww_data['RECO_DT_{u}_05'.format(u=uvar)], 'data2':ww_data['RECO_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            ww['ranges2'].append({'label':'RECO_DT_{u}_16-84'.format(u=uvar), 'data1':ww_data['RECO_DT_{u}_16'.format(u=uvar)], 'data2':ww_data['RECO_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            ww['ranges2'].append({'label':'RECO_DT_{u}_25-75'.format(u=uvar), 'data1':ww_data['RECO_DT_{u}_25'.format(u=uvar)], 'data2':ww_data['RECO_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        mm = {'ts': mm_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':mm_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #mm['lines'].append({'label':'RECO_NT_VUT_U50', 'data':mm_data['RECO_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            mm['lines'].append({'label':'RECO_NT_{u}_REF'.format(u=uvar), 'data':mm_data['RECO_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            mm['ranges'].append({'label':'RECO_NT_{u}_05-95'.format(u=uvar), 'data1':mm_data['RECO_NT_{u}_05'.format(u=uvar)], 'data2':mm_data['RECO_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            mm['ranges'].append({'label':'RECO_NT_{u}_16-84'.format(u=uvar), 'data1':mm_data['RECO_NT_{u}_16'.format(u=uvar)], 'data2':mm_data['RECO_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            mm['ranges'].append({'label':'RECO_NT_{u}_25-75'.format(u=uvar), 'data1':mm_data['RECO_NT_{u}_25'.format(u=uvar)], 'data2':mm_data['RECO_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #mm['lines2'].append({'label':'RECO_DT_VUT_U50', 'data':mm_data['RECO_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            mm['lines2'].append({'label':'RECO_DT_{u}_REF'.format(u=uvar), 'data':mm_data['RECO_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            mm['ranges2'].append({'label':'RECO_DT_{u}_05-95'.format(u=uvar), 'data1':mm_data['RECO_DT_{u}_05'.format(u=uvar)], 'data2':mm_data['RECO_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            mm['ranges2'].append({'label':'RECO_DT_{u}_16-84'.format(u=uvar), 'data1':mm_data['RECO_DT_{u}_16'.format(u=uvar)], 'data2':mm_data['RECO_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            mm['ranges2'].append({'label':'RECO_DT_{u}_25-75'.format(u=uvar), 'data1':mm_data['RECO_DT_{u}_25'.format(u=uvar)], 'data2':mm_data['RECO_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        yy = {'ts': yy_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':yy_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            yy['lines'].append({'label':'RECO_NT_{u}_U50'.format(u=uvar), 'data':yy_data['RECO_NT_{u}_USTAR50'.format(u=uvar)], 'color':COLOR_NT_U50, 'alpha':1})
            yy['lines'].append({'label':'RECO_NT_{u}_REF'.format(u=uvar), 'data':yy_data['RECO_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            yy['ranges'].append({'label':'RECO_NT_{u}_05-95'.format(u=uvar), 'data1':yy_data['RECO_NT_{u}_05'.format(u=uvar)], 'data2':yy_data['RECO_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            yy['ranges'].append({'label':'RECO_NT_{u}_16-84'.format(u=uvar), 'data1':yy_data['RECO_NT_{u}_16'.format(u=uvar)], 'data2':yy_data['RECO_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            yy['ranges'].append({'label':'RECO_NT_{u}_25-75'.format(u=uvar), 'data1':yy_data['RECO_NT_{u}_25'.format(u=uvar)], 'data2':yy_data['RECO_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            yy['lines2'].append({'label':'RECO_DT_{u}_U50'.format(u=uvar), 'data':yy_data['RECO_DT_{u}_USTAR50'.format(u=uvar)], 'color':COLOR_DT_U50, 'alpha':1})
            yy['lines2'].append({'label':'RECO_DT_{u}_REF'.format(u=uvar), 'data':yy_data['RECO_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            yy['ranges2'].append({'label':'RECO_DT_{u}_05-95'.format(u=uvar), 'data1':yy_data['RECO_DT_{u}_05'.format(u=uvar)], 'data2':yy_data['RECO_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            yy['ranges2'].append({'label':'RECO_DT_{u}_16-84'.format(u=uvar), 'data1':yy_data['RECO_DT_{u}_16'.format(u=uvar)], 'data2':yy_data['RECO_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            yy['ranges2'].append({'label':'RECO_DT_{u}_25-75'.format(u=uvar), 'data1':yy_data['RECO_DT_{u}_25'.format(u=uvar)], 'data2':yy_data['RECO_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        plot_nee_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                    title="{s} - RECO".format(s=siteid),
                    y_label='RECO',
                    filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='RECO', fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                    show=False)

        ### GPP
        hh = {'ts': hh_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':hh_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #hh['lines'].append({'label':'GPP_NT_VUT_U50', 'data':hh_data['GPP_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            hh['lines'].append({'label':'GPP_NT_{u}_REF'.format(u=uvar), 'data':hh_data['GPP_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            hh['ranges'].append({'label':'GPP_NT_{u}_05-95'.format(u=uvar), 'data1':hh_data['GPP_NT_{u}_05'.format(u=uvar)], 'data2':hh_data['GPP_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            hh['ranges'].append({'label':'GPP_NT_{u}_16-84'.format(u=uvar), 'data1':hh_data['GPP_NT_{u}_16'.format(u=uvar)], 'data2':hh_data['GPP_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            hh['ranges'].append({'label':'GPP_NT_{u}_25-75'.format(u=uvar), 'data1':hh_data['GPP_NT_{u}_25'.format(u=uvar)], 'data2':hh_data['GPP_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #hh['lines2'].append({'label':'GPP_DT_VUT_U50', 'data':hh_data['GPP_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            hh['lines2'].append({'label':'GPP_DT_{u}_REF'.format(u=uvar), 'data':hh_data['GPP_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            hh['ranges2'].append({'label':'GPP_DT_{u}_05-95'.format(u=uvar), 'data1':hh_data['GPP_DT_{u}_05'.format(u=uvar)], 'data2':hh_data['GPP_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            hh['ranges2'].append({'label':'GPP_DT_{u}_16-84'.format(u=uvar), 'data1':hh_data['GPP_DT_{u}_16'.format(u=uvar)], 'data2':hh_data['GPP_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            hh['ranges2'].append({'label':'GPP_DT_{u}_25-75'.format(u=uvar), 'data1':hh_data['GPP_DT_{u}_25'.format(u=uvar)], 'data2':hh_data['GPP_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        dd = {'ts': dd_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':dd_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #dd['lines'].append({'label':'GPP_NT_VUT_U50', 'data':dd_data['GPP_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            dd['lines'].append({'label':'GPP_NT_{u}_REF'.format(u=uvar), 'data':dd_data['GPP_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            dd['ranges'].append({'label':'GPP_NT_{u}_05-95'.format(u=uvar), 'data1':dd_data['GPP_NT_{u}_05'.format(u=uvar)], 'data2':dd_data['GPP_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            dd['ranges'].append({'label':'GPP_NT_{u}_16-84'.format(u=uvar), 'data1':dd_data['GPP_NT_{u}_16'.format(u=uvar)], 'data2':dd_data['GPP_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            dd['ranges'].append({'label':'GPP_NT_{u}_25-75'.format(u=uvar), 'data1':dd_data['GPP_NT_{u}_25'.format(u=uvar)], 'data2':dd_data['GPP_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #dd['lines2'].append({'label':'GPP_DT_VUT_U50', 'data':dd_data['GPP_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            dd['lines2'].append({'label':'GPP_DT_{u}_REF'.format(u=uvar), 'data':dd_data['GPP_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            dd['ranges2'].append({'label':'GPP_DT_{u}_05-95'.format(u=uvar), 'data1':dd_data['GPP_DT_{u}_05'.format(u=uvar)], 'data2':dd_data['GPP_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            dd['ranges2'].append({'label':'GPP_DT_{u}_16-84'.format(u=uvar), 'data1':dd_data['GPP_DT_{u}_16'.format(u=uvar)], 'data2':dd_data['GPP_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            dd['ranges2'].append({'label':'GPP_DT_{u}_25-75'.format(u=uvar), 'data1':dd_data['GPP_DT_{u}_25'.format(u=uvar)], 'data2':dd_data['GPP_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        ww = {'ts': ww_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':ww_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #ww['lines'].append({'label':'GPP_NT_VUT_U50', 'data':ww_data['GPP_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            ww['lines'].append({'label':'GPP_NT_{u}_REF'.format(u=uvar), 'data':ww_data['GPP_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            ww['ranges'].append({'label':'GPP_NT_{u}_05-95'.format(u=uvar), 'data1':ww_data['GPP_NT_{u}_05'.format(u=uvar)], 'data2':ww_data['GPP_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            ww['ranges'].append({'label':'GPP_NT_{u}_16-84'.format(u=uvar), 'data1':ww_data['GPP_NT_{u}_16'.format(u=uvar)], 'data2':ww_data['GPP_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            ww['ranges'].append({'label':'GPP_NT_{u}_25-75'.format(u=uvar), 'data1':ww_data['GPP_NT_{u}_25'.format(u=uvar)], 'data2':ww_data['GPP_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #ww['lines2'].append({'label':'GPP_DT_VUT_U50', 'data':ww_data['GPP_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            ww['lines2'].append({'label':'GPP_DT_{u}_REF'.format(u=uvar), 'data':ww_data['GPP_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            ww['ranges2'].append({'label':'GPP_DT_{u}_05-95'.format(u=uvar), 'data1':ww_data['GPP_DT_{u}_05'.format(u=uvar)], 'data2':ww_data['GPP_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            ww['ranges2'].append({'label':'GPP_DT_{u}_16-84'.format(u=uvar), 'data1':ww_data['GPP_DT_{u}_16'.format(u=uvar)], 'data2':ww_data['GPP_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            ww['ranges2'].append({'label':'GPP_DT_{u}_25-75'.format(u=uvar), 'data1':ww_data['GPP_DT_{u}_25'.format(u=uvar)], 'data2':ww_data['GPP_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        mm = {'ts': mm_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':mm_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            #mm['lines'].append({'label':'GPP_NT_VUT_U50', 'data':mm_data['GPP_NT_VUT_USTAR50'], 'color':COLOR_NT_U50, 'alpha':1})
            mm['lines'].append({'label':'GPP_NT_{u}_REF'.format(u=uvar), 'data':mm_data['GPP_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            mm['ranges'].append({'label':'GPP_NT_{u}_05-95'.format(u=uvar), 'data1':mm_data['GPP_NT_{u}_05'.format(u=uvar)], 'data2':mm_data['GPP_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            mm['ranges'].append({'label':'GPP_NT_{u}_16-84'.format(u=uvar), 'data1':mm_data['GPP_NT_{u}_16'.format(u=uvar)], 'data2':mm_data['GPP_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            mm['ranges'].append({'label':'GPP_NT_{u}_25-75'.format(u=uvar), 'data1':mm_data['GPP_NT_{u}_25'.format(u=uvar)], 'data2':mm_data['GPP_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            #mm['lines2'].append({'label':'GPP_DT_VUT_U50', 'data':mm_data['GPP_DT_VUT_USTAR50'], 'color':COLOR_DT_U50, 'alpha':1})
            mm['lines2'].append({'label':'GPP_DT_{u}_REF'.format(u=uvar), 'data':mm_data['GPP_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            mm['ranges2'].append({'label':'GPP_DT_{u}_05-95'.format(u=uvar), 'data1':mm_data['GPP_DT_{u}_05'.format(u=uvar)], 'data2':mm_data['GPP_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            mm['ranges2'].append({'label':'GPP_DT_{u}_16-84'.format(u=uvar), 'data1':mm_data['GPP_DT_{u}_16'.format(u=uvar)], 'data2':mm_data['GPP_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            mm['ranges2'].append({'label':'GPP_DT_{u}_25-75'.format(u=uvar), 'data1':mm_data['GPP_DT_{u}_25'.format(u=uvar)], 'data2':mm_data['GPP_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        yy = {'ts': yy_timestamps,
              'lines': [],
              'lines2': [],
              'ranges': [],
              'ranges2': [],
              'qc': {'label':'NEE_{u}_MEAN_QC'.format(u=uvar), 'data':yy_data['NEE_{u}_MEAN_QC'.format(u=uvar)], 'color':COLOR_QC, 'alpha':1}
        }
        if not nt_skip:
            yy['lines'].append({'label':'GPP_NT_{u}_U50'.format(u=uvar), 'data':yy_data['GPP_NT_{u}_USTAR50'.format(u=uvar)], 'color':COLOR_NT_U50, 'alpha':1})
            yy['lines'].append({'label':'GPP_NT_{u}_REF'.format(u=uvar), 'data':yy_data['GPP_NT_{u}_REF'.format(u=uvar)], 'color':COLOR_NT_REF, 'alpha':1})
            yy['ranges'].append({'label':'GPP_NT_{u}_05-95'.format(u=uvar), 'data1':yy_data['GPP_NT_{u}_05'.format(u=uvar)], 'data2':yy_data['GPP_NT_{u}_95'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            yy['ranges'].append({'label':'GPP_NT_{u}_16-84'.format(u=uvar), 'data1':yy_data['GPP_NT_{u}_16'.format(u=uvar)], 'data2':yy_data['GPP_NT_{u}_84'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
            yy['ranges'].append({'label':'GPP_NT_{u}_25-75'.format(u=uvar), 'data1':yy_data['GPP_NT_{u}_25'.format(u=uvar)], 'data2':yy_data['GPP_NT_{u}_75'.format(u=uvar)], 'color':COLOR_NT_RNG, 'alpha':0.40})
        if not dt_skip:
            yy['lines2'].append({'label':'GPP_DT_{u}_U50'.format(u=uvar), 'data':yy_data['GPP_DT_{u}_USTAR50'.format(u=uvar)], 'color':COLOR_DT_U50, 'alpha':1})
            yy['lines2'].append({'label':'GPP_DT_{u}_REF'.format(u=uvar), 'data':yy_data['GPP_DT_{u}_REF'.format(u=uvar)], 'color':COLOR_DT_REF, 'alpha':1})
            yy['ranges2'].append({'label':'GPP_DT_{u}_05-95'.format(u=uvar), 'data1':yy_data['GPP_DT_{u}_05'.format(u=uvar)], 'data2':yy_data['GPP_DT_{u}_95'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            yy['ranges2'].append({'label':'GPP_DT_{u}_16-84'.format(u=uvar), 'data1':yy_data['GPP_DT_{u}_16'.format(u=uvar)], 'data2':yy_data['GPP_DT_{u}_84'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})
            yy['ranges2'].append({'label':'GPP_DT_{u}_25-75'.format(u=uvar), 'data1':yy_data['GPP_DT_{u}_25'.format(u=uvar)], 'data2':yy_data['GPP_DT_{u}_75'.format(u=uvar)], 'color':COLOR_DT_RNG, 'alpha':0.40})

        plot_nee_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                    title="{s} - GPP".format(s=siteid),
                    y_label='GPP',
                    filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='GPP', fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                    show=False)


    ### LE
    hh = {'ts': hh_timestamps,
          'lines': [
                    {'label':'LE_F_MDS', 'data':hh_data['LE_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'LE_CORR', 'data':hh_data['LE_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [
                     {'label':'LE_CORR_25-75', 'data1':hh_data['LE_CORR_25'], 'data2':hh_data['LE_CORR_75'], 'color':COLOR_RNG, 'alpha':0.40},
                     ],
          'qc': {'label':'LE_F_MDS_QC', 'data':hh_data['LE_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    dd = {'ts': dd_timestamps,
          'lines': [
                    {'label':'LE_F_MDS', 'data':dd_data['LE_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'LE_CORR', 'data':dd_data['LE_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [
                     {'label':'LE_CORR_25-75', 'data1':dd_data['LE_CORR_25'], 'data2':dd_data['LE_CORR_75'], 'color':COLOR_RNG, 'alpha':0.40},
                     ],
          'qc': {'label':'LE_F_MDS_QC', 'data':dd_data['LE_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    ww = {'ts': ww_timestamps,
          'lines': [
                    {'label':'LE_F_MDS', 'data':ww_data['LE_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'LE_CORR', 'data':ww_data['LE_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [],
          'qc': {'label':'LE_F_MDS_QC', 'data':ww_data['LE_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    mm = {'ts': mm_timestamps,
          'lines': [
                    {'label':'LE_F_MDS', 'data':mm_data['LE_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'LE_CORR', 'data':mm_data['LE_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [],
          'qc': {'label':'LE_F_MDS_QC', 'data':mm_data['LE_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    yy = {'ts': yy_timestamps,
          'lines': [
                    {'label':'LE_F_MDS', 'data':yy_data['LE_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'LE_CORR', 'data':yy_data['LE_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [],
          'qc': {'label':'LE_F_MDS_QC', 'data':yy_data['LE_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }

    plot_nee_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                 title="{s} - LE".format(s=siteid),
                 y_label='LE',
                 filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='LE', fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                 show=False)


    ### H
    hh = {'ts': hh_timestamps,
          'lines': [
                    {'label':'H_F_MDS', 'data':hh_data['H_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'H_CORR', 'data':hh_data['H_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [
                     {'label':'H_CORR_25-75', 'data1':hh_data['H_CORR_25'], 'data2':hh_data['H_CORR_75'], 'color':COLOR_RNG, 'alpha':0.50},
                     ],
          'qc': {'label':'H_F_MDS_QC', 'data':hh_data['H_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    dd = {'ts': dd_timestamps,
          'lines': [
                    {'label':'H_F_MDS', 'data':dd_data['H_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'H_CORR', 'data':dd_data['H_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [
                     {'label':'H_CORR_25-75', 'data1':dd_data['H_CORR_25'], 'data2':dd_data['H_CORR_75'], 'color':COLOR_RNG, 'alpha':0.50},
                     ],
          'qc': {'label':'H_F_MDS_QC', 'data':dd_data['H_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    ww = {'ts': ww_timestamps,
          'lines': [
                    {'label':'H_F_MDS', 'data':ww_data['H_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'H_CORR', 'data':ww_data['H_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [],
          'qc': {'label':'H_F_MDS_QC', 'data':ww_data['H_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    mm = {'ts': mm_timestamps,
          'lines': [
                    {'label':'H_F_MDS', 'data':mm_data['H_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'H_CORR', 'data':mm_data['H_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [],
          'qc': {'label':'H_F_MDS_QC', 'data':mm_data['H_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }
    yy = {'ts': yy_timestamps,
          'lines': [
                    {'label':'H_F_MDS', 'data':yy_data['H_F_MDS'], 'color':COLOR_U50, 'alpha':1},
                    {'label':'H_CORR', 'data':yy_data['H_CORR'], 'color':COLOR_MEAN, 'alpha':1},
                    ],
          'ranges': [],
          'qc': {'label':'H_F_MDS_QC', 'data':yy_data['H_F_MDS_QC'], 'color':COLOR_QC, 'alpha':1}
    }

    plot_nee_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                 title="{s} - H".format(s=siteid),
                 y_label='H',
                 filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='H', fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                 show=False)
                 
    
    # METEO PLOTS
    columns = set()
    for des_data in ['HH','DD','WW','MM','YY']:
        if des_data == 'HH':
            x_data = hh_data.copy()
        if des_data == 'DD':
            x_data = dd_data.copy()
        if des_data == 'WW':
            x_data = ww_data.copy()
        if des_data == 'MM':
            x_data = mm_data.copy()
        if des_data == 'YY':
            x_data = yy_data.copy()
        for col_x in list(x_data.dtype.names):
            if ( (col_x.startswith('NEE_'))or(col_x.startswith('RECO_'))or(col_x.startswith('GPP_'))or(col_x.startswith('LE_'))or(col_x.startswith('H_')) ):
                continue
            if col_x.startswith('TIMESTAMP'):
                log.debug('skipped to plot column: %s' % col_x)
                continue
            if ((col_x == "DAY_D")or(col_x == "DAY_RANDUNC_N")or(col_x == "EBC_CF_METHOD")or(col_x == "EBC_CF_N")or(col_x == "NIGHT")or(col_x == "NIGHT_D")or(col_x == "NIGHT_RANDUNC_N")):
                log.debug('skipped to plot column: %s' % col_x)
                continue
            if ((col_x == "RH")or(col_x == "SW_IN_POT")or(col_x == "WD")):
                log.debug('skipped to plot column: %s' % col_x)
                continue
            columns.add(col_x)
        del x_data

    columns = list(columns)
    columns.sort()
    
    log.debug("columns to plot (%d): %s" % (len(columns), '; '.join(columns)))
    dict_slope = {}
    for var_name_main in ["LW_IN","LW_IN_JSB","P","PA","SW_IN","TA","VPD","WS"]: # "CO2","G",
        if var_name_main.startswith("TS_F_MDS"):
            continue
        if var_name_main.startswith("SWC_F_MDS"):
            continue
        var_name_mds = '%s_F_MDS' % var_name_main if '%s_F_MDS' % var_name_main in columns else '%s_F' % var_name_main 
        
        var_name_era = '%s_ERA' % var_name_main 
        var_name_f = '%s_F' % var_name_main 
        var_name_mds_qc = '%s_F_MDS_QC' % var_name_main if '%s_F_MDS_QC' % var_name_main in columns else '%s_F_QC' % var_name_main 
        if var_name_main == 'WS':
            var_name_mds = 'WS'
        if var_name_main == 'LW_IN_JSB':
            var_name_mds = 'LW_IN_JSB'
        if var_name_main == 'PA':
            var_name_mds = 'PA'
        if var_name_main == 'P':
            var_name_mds = 'P'

        if not var_name_mds in columns: 
            var_name_mds = '';
        if not var_name_era in columns: 
            var_name_era = '';
        if not var_name_f in columns: 
            var_name_f = '';
        if not var_name_mds_qc in columns: 
            var_name_mds_qc = '';
            
        if var_name_f == var_name_mds:
            var_name_mds = ""
        
        if ( (not var_name_mds == '')and(not var_name_era == '')and(not var_name_f == '')and(not var_name_mds_qc == '') ):
                
            log.debug('')
            log.debug('create figure for variables: %s' % ( '; '.join([var_name_mds, var_name_era,var_name_f,var_name_mds_qc])) )
            # use *_MDS_QC as var_name_mds_qc
            hh = dict_plot(x_timestamps=hh_timestamps,x_data=hh_data,var_name_mds=var_name_mds,var_name_era=var_name_era,var_name_f=var_name_f,
                var_name_mds_qc = var_name_mds_qc,
                linestyle_era='',linewidth_era=2,marker_era='.',markersize_era= 10,
                linestyle_mds='',linewidth_mds=2,marker_mds='.',markersize_mds= 5,
                linestyle_f='',  linewidth_f  =2,marker_f  ='.',markersize_f  = 2,isHH = 1
            )
            # use *_F_QC as var_name_mds_qc
            hh2 = dict_plot(x_timestamps=hh_timestamps,x_data=hh_data,var_name_mds=var_name_mds,var_name_era=var_name_era,var_name_f=var_name_f,
                var_name_mds_qc = '%s_F_QC' % var_name_main,
                linestyle_era='',linewidth_era=2,marker_era='.',markersize_era= 10,
                linestyle_mds='',linewidth_mds=2,marker_mds='.',markersize_mds= 5,
                linestyle_f='',  linewidth_f  =2,marker_f  ='.',markersize_f  = 2,isHH = 1
            )
            # no modify F_MDS_QC
            hh3 = dict_plot(x_timestamps=hh_timestamps,x_data=hh_data,var_name_mds=var_name_mds,var_name_era=var_name_era,var_name_f=var_name_f,
                var_name_mds_qc = var_name_mds_qc,
                linestyle_era='',linewidth_era=2,marker_era='.',markersize_era= 10,
                linestyle_mds='',linewidth_mds=2,marker_mds='.',markersize_mds= 5,
                linestyle_f='',  linewidth_f  =2,marker_f  ='.',markersize_f  = 2,isHH = 0
            )
            # use *_MDS_QC as var_name_mds_qc
            dd = dict_plot(x_timestamps=dd_timestamps,x_data=dd_data,var_name_mds=var_name_mds,var_name_era=var_name_era,var_name_f=var_name_f,
                var_name_mds_qc = var_name_mds_qc,
                linestyle_era='-',linewidth_era=6,marker_era='',markersize_era= 10,
                linestyle_mds='-',linewidth_mds=3,marker_mds='',markersize_mds= 5,
                linestyle_f='--',linewidth_f   =1,marker_f ='.',markersize_f  = 2,
            )
            # use *_F_QC as var_name_mds_qc
            dd2 = dict_plot(x_timestamps=dd_timestamps,x_data=dd_data,var_name_mds=var_name_mds,var_name_era=var_name_era,var_name_f=var_name_f,
                var_name_mds_qc = '%s_F_QC' % var_name_main,
                linestyle_era='-',linewidth_era=6,marker_era='',markersize_era= 10,
                linestyle_mds='-',linewidth_mds=3,marker_mds='',markersize_mds= 5,
                linestyle_f='--',linewidth_f   =1,marker_f ='.',markersize_f  = 2,
            )
            ww = dict_plot(x_timestamps=ww_timestamps,x_data=ww_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_era='-',linewidth_era=6,marker_era='',markersize_era= 10,
                linestyle_mds='-',linewidth_mds=3,marker_mds='',markersize_mds= 5,
                linestyle_f='--',linewidth_f   =1,marker_f ='.',markersize_f  = 2,
            )
            mm = dict_plot(x_timestamps=mm_timestamps,x_data=mm_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_era='-',linewidth_era=6,marker_era='',markersize_era= 10,
                linestyle_mds='-',linewidth_mds=3,marker_mds='',markersize_mds= 5,
                linestyle_f='--',linewidth_f   =1,marker_f ='.',markersize_f  = 2,
            )
            yy = dict_plot(x_timestamps=yy_timestamps,x_data=yy_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_era='-',linewidth_era=6,marker_era='',markersize_era= 10,
                linestyle_mds='-',linewidth_mds=3,marker_mds='',markersize_mds= 5,
                linestyle_f='--',linewidth_f   =1,marker_f ='.',markersize_f  = 2,
            )
            
            plot_meteo_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                         title="{s} - {zz}".format(s=siteid,zz=var_name_main),
                         y_label=var_name_main,
                         filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f=var_name_main, fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                         show=False)
            """TODO
            plot_nee_uncHH(hh=hh, dd=dd, 
               title="{s} - {zz}".format(s=siteid,zz=var_name_main),
                 y_label=var_name_main,
                 filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f=var_name_main, fy=first_year, ly=last_year, vd=version_data, vp=version_processing).replace('.png','_hhdd.png'),
                 show=False)"""
            if var_name_main in ["LW_IN","LW_IN_JSB","SW_IN","TA","VPD"]:
                plot_nee_uncREF(hh=hh, dd=dd, hh2=hh2, dd2=dd2, 
                  title="{s} - {zz}".format(s=siteid,zz=var_name_main),
                  y_label=var_name_main,
                  filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f=var_name_main, fy=first_year, ly=last_year, vd=version_data, vp=version_processing).replace('.png','_hhdd_ref.png'),
                  show=False)
            
            dict_slope[var_name_main] = hh3
            
            del hh, dd,ww,mm,yy,hh2,dd2,hh3
            
        var_name_mds_qc2 = '%s_F_QC' % var_name_main
        for v_to_remove in [var_name_mds,var_name_era,var_name_f,var_name_mds_qc,var_name_mds_qc2]:
            if v_to_remove == '':
                continue
            if not v_to_remove in columns:
                continue
            log.debug("remove %s from column name list" % v_to_remove)
            columns.remove(v_to_remove)
        log.debug("columns to plot (%d): %s" % (len(columns), '; '.join(columns)))
        
    print(dict_slope.keys())
    # plot slopes
    plot_slopes(dict_slope, 
       #title="{s} - {zz}".format(s=siteid,zz=var_name_main),
       #y_label=var_name_main,
       filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f='slopes', fy=first_year, ly=last_year, vd=version_data, vp=version_processing).replace('.png','_slopes.png'),
       show=False)

    # "TS_F_MDS_*", "SWC_F_MDS_*" PLOTS
    """
    TS_F_MDS_1
    TS_F_MDS_1_QC
    SWC_F_MDS_1
    SWC_F_MDS_1_QC

    for des_var_name_main in ["TS_F_MDS","SWC_F_MDS"]:
        cnt_v = 0
        while (1):
            # check "TS_F_MDS_*"
            check_des_var_name_main = [x for x in columns if x.startswith(des_var_name_main)]
            if len(check_des_var_name_main) == 0:
                log.debug('no variable starts with: %s' % ( des_var_name_main ))
                break
            cnt_v = cnt_v + 1
            var_name_main = '%s_%d' % (des_var_name_main,cnt_v)
            if not var_name_main in columns:
                log.debug('variable %s not exist, skipped' % ( var_name_main ))
                continue
            
            var_name_mds = var_name_main
            var_name_era = ''
            var_name_f = ''
            var_name_mds_qc = '%s_QC' % var_name_main

            log.debug('create figure for variables: %s' % ( '; '.join([var_name_mds, var_name_era,var_name_f,var_name_mds_qc])) )

            hh = dict_plot(x_timestamps=hh_timestamps,x_data=hh_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='',linewidth_mds=2,marker_mds='.',
                linestyle_era='',linewidth_era=2,marker_era='.',
                linestyle_f='',linewidth_f=2,marker_f='o',isHH=1
            )
            
            dd = dict_plot(x_timestamps=dd_timestamps,x_data=dd_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            ww = dict_plot(x_timestamps=ww_timestamps,x_data=ww_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            mm = dict_plot(x_timestamps=mm_timestamps,x_data=mm_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            yy = dict_plot(x_timestamps=yy_timestamps,x_data=yy_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            
            plot_meteo_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                         title="{s} - {zz}".format(s=siteid,zz=var_name_main),
                         y_label=var_name_main,
                         filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f=var_name_main, fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                         show=False)
            del hh, dd,ww,mm,yy
            var_name_mds_qc2 = '%s_F_QC' % var_name_main
            for v_to_remove in [var_name_mds,var_name_era,var_name_f,var_name_mds_qc,var_name_mds_qc2]:
                if v_to_remove == '':
                    continue
                if not v_to_remove in columns:
                    continue
                log.debug("remove %s from column name list" % v_to_remove)
                columns.remove(v_to_remove)
            log.debug("columns to plot (%d): %s" % (len(columns), '; '.join(columns)))
            
    # OTHER VARIABLES
    while len(columns) > 0:
        var_name_main = columns[1]
        
        var_name_mds = var_name_main
        var_name_era = ''
        var_name_f = ''
        var_name_mds_qc = '%s_QC' % var_name_main
        if not var_name_mds_qc in columns:
            var_name_mds_qc = ''
        
        if ( (not var_name_mds == '')and(not var_name_era == '')and(not var_name_f == '')and(not var_name_mds_qc == '') ):
            log.debug('create figure for variables: %s' % ( '; '.join([var_name_mds, var_name_era,var_name_f,var_name_mds_qc])) )
            
            hh = dict_plot(x_timestamps=hh_timestamps,x_data=hh_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='',linewidth_mds=2,marker_mds='.',
                linestyle_era='',linewidth_era=2,marker_era='.',
                linestyle_f='',linewidth_f=2,marker_f='o',isHH=1
            )
            dd = dict_plot(x_timestamps=dd_timestamps,x_data=dd_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            ww = dict_plot(x_timestamps=ww_timestamps,x_data=ww_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            mm = dict_plot(x_timestamps=mm_timestamps,x_data=mm_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            yy = dict_plot(x_timestamps=yy_timestamps,x_data=yy_data,var_name_mds=var_name_mds,var_name_mds_qc = var_name_mds_qc,var_name_era=var_name_era,var_name_f=var_name_f,
                linestyle_mds='-',linewidth_mds=6,marker_mds='',
                linestyle_era='-',linewidth_era=3,marker_era='',
                linestyle_f='--',linewidth_f=1,marker_f='o'
            )
            
            plot_meteo_unc(hh=hh, dd=dd, ww=ww, mm=mm, yy=yy,
                         title="{s} - {zz}".format(s=siteid,zz=var_name_main),
                         y_label=var_name_main,
                         filename=prodfile_figure_template.format(s=siteid, sd=sitedir, f=var_name_main, fy=first_year, ly=last_year, vd=version_data, vp=version_processing),
                         show=False)
            del hh, dd,ww,mm,yy
        var_name_mds_qc2 = '%s_F_QC' % var_name_main
        for v_to_remove in [var_name_mds,var_name_era,var_name_f,var_name_mds_qc,var_name_mds_qc2]:
            if v_to_remove == '':
                continue
            if not v_to_remove in columns:
                continue
            log.debug("remove %s from column name list" % v_to_remove)
            columns.remove(v_to_remove)
        log.debug("columns to plot (%d): %s" % (len(columns), '; '.join(columns)))
    """

    auxnee_plots(
        csv_path=os.path.join(os.path.dirname(prodfile_figure_template),
PRODFILE_AUX_TEMPLATE_F.format(s=siteid, aux="BIF", fy=first_year, ly=last_year, vd=version_data, vp=version_processing)),#args.out_dir,
 #PRODFILE_AUX_TEMPLATE, #args.csv_path,
        out_path=prodfile_figure_template.format(s=siteid, sd=sitedir, f="USTAR_PERCENTILES", fy=first_year, ly=last_year, vd=version_data, vp=version_processing),#args.out_dir,
        hh_csv=hh_filename, #args.hh_csv,
        yy_csv=yy_filename, #args.yy_csv,
        #log_level=args.log_level,
        log=log,
        siteid=siteid
    )


    log.info("Generation of plots for site {s} finished".format(s=siteid))

if __name__ == '__main__':
    sys.exit("ERROR: cannot run independently")

