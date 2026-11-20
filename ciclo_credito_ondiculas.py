"""
Ciclo de la cartera de crédito real: análisis de ondículas + componentes no
observados + clasificación de fases (en la línea del Recuadro 3 del REF de
junio de 2026, Banco de México).
 
Pasos
  1. Prepara la serie: 100*log, se quitan tendencia lineal, estacionalidad
     determinística y los outliers de mar-may 2020.
  2. Transformada continua de ondículas (Morlet) -> espectro de potencia,
     espectro global, cono de influencia y significancia vs. ruido rojo AR(1)
     (Torrence y Compo, 1998; Aguiar-Conraria y Soares, 2011).
  3. Periodo dominante = máximo del espectro global (sólo puntos dentro del
     cono de influencia), dentro de la banda de ciclos financieros.
  4. Modelo de componentes no observados con ciclo NO amortiguado y periodo
     fijo en el que dieron las ondículas.
  5. Fases del ciclo con bandas al 95%: expansión, desaceleración,
     estancamiento, recuperación.
 
Uso:  python ciclo_credito_ondiculas.py CarteraDeflactada.xlsx [log|nivel] [columna]
Requiere: numpy, pandas, matplotlib, statsmodels, pycwt (pip install pycwt)
"""
import sys
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import statsmodels.api as sm
import pycwt
 
warnings.filterwarnings("ignore")
 
# ===========================================================================
# 0. Parámetros
# ===========================================================================
ARCHIVO = sys.argv[1] if len(sys.argv) > 1 else "CarteraDeflactada.xlsx"
FECHAS_AO = ["2020-03-01", "2020-04-01", "2020-05-01"]   # outliers aditivos
BANDA_CICLO = (2.0, 15.0)   # años: banda donde se busca el periodo del ciclo
RECORTE = 13                # obs. iniciales afectadas por la inicialización difusa
import os
# Periodo en años; None = lo eligen las ondículas. También se puede pasar
# con la variable de entorno PERIODO (p. ej. PERIODO=9 para el del REF).
PERIODO_MANUAL = float(os.environ["PERIODO"]) if os.environ.get("PERIODO") else None
TRANSFORMACION = sys.argv[2] if len(sys.argv) > 2 else "log"   # "log" o "nivel"
 
# ===========================================================================
# 1. Datos
# ===========================================================================
# La primera columna es la fecha; COLUMNA elige la serie (por nombre o
# posición, 1 = primera serie después de la fecha).
COLUMNA = sys.argv[3] if len(sys.argv) > 3 else "1"
df = pd.read_excel(ARCHIVO)
df = df.set_index(pd.to_datetime(df.iloc[:, 0])).iloc[:, 1:]
col = df.columns[int(COLUMNA) - 1] if COLUMNA.isdigit() else COLUMNA
s = df[col].astype(float).asfreq("MS")
NOMBRE = "".join(ch for ch in str(col) if ch.isalnum())[:12]
if TRANSFORMACION == "log":
    y = 100 * np.log(s)          # componentes en ~% directamente
    ETIQUETA = "100·log cartera real"
else:
    y = s / 1e3                  # niveles (en miles de las unidades originales), como el REF
    ETIQUETA = "Cartera real (niveles / 1000)"
SUF = (("" if TRANSFORMACION == "log" else "_niveles") + (f"_{NOMBRE}" if len(sys.argv) > 3 else "")
       + (f"_P{PERIODO_MANUAL:g}" if PERIODO_MANUAL else ""))
N = len(y)
 
X_ao = pd.DataFrame({f"AO_{d[:7]}": (y.index == d).astype(float) for d in FECHAS_AO},
                    index=y.index)
 
# ===========================================================================
# 2. Preparación para ondículas
# ===========================================================================
# La CWT supone una serie sin tendencia: si se la dejamos, toda la potencia se
# va a los periodos más largos. Quitamos por MCO una tendencia lineal, las
# medias mensuales y los outliers de 2020. NO usamos tasas de crecimiento
# porque la diferencia anual atenúa justo las frecuencias bajas que buscamos
# (su ganancia a un periodo de 9 años es ~0.68 y a 20 años ~0.31).
t = np.arange(N)
meses = pd.get_dummies(y.index.month, prefix="m", drop_first=True).astype(float)
meses.index = y.index
Z = sm.add_constant(pd.concat([pd.Series(t, index=y.index, name="t"), meses, X_ao], axis=1))
x = sm.OLS(y, Z).fit().resid
x_std = (x - x.mean()) / x.std()
 
# Robustez: tasa de crecimiento anual
g = (y - y.shift(12)).dropna() if TRANSFORMACION == "log" else (100 * (s / s.shift(12) - 1)).dropna()
g_std = (g - g.mean()) / g.std()
 
 
def ondiculas(serie):
    """CWT Morlet con significancia frente a ruido rojo AR(1)."""
    dt = 1 / 12                   # en años
    dj = 1 / 12                   # 12 sub-octavas por octava
    s0 = 2 * dt                   # escala mínima (periodo ~ 2 meses)
    J = int(np.log2(len(serie) * dt / s0) / dj)
    madre = pycwt.Morlet(6)       # omega0 = 6: buen balance tiempo-frecuencia
    sig = serie.values
    wave, scales, freqs, coi, _, _ = pycwt.cwt(sig, dt, dj, s0, J, madre)
    power = np.abs(wave) ** 2
    period = 1 / freqs
 
    # Hipótesis nula: ruido rojo AR(1) con el alfa estimado de la serie
    # (pycwt.ar1 falla con series tan persistentes; usamos la autocorrelación
    #  de orden 1, que es el estimador MCO del AR(1) con la serie centrada)
    alpha = min(np.corrcoef(sig[:-1], sig[1:])[0, 1], 0.99)
    signif, _ = pycwt.significance(1.0, dt, scales, 0, alpha,
                                   significance_level=0.95, wavelet=madre)
    sig95 = power / signif[:, None]          # > 1: significativo al 95%
 
    # Máscara del cono de influencia (fuera del cono hay efectos de borde)
    dentro = period[:, None] <= coi[None, :]
 
    # Espectro global (promedio en el tiempo) y su significancia
    glob = power.mean(axis=1)
    glob_coi = np.where(dentro, power, np.nan)
    n_dentro = dentro.sum(axis=1)
    glob_coi = np.where(n_dentro > 0, np.nanmean(glob_coi, axis=1), np.nan)
    dof = len(sig) - scales
    glob_sig, _ = pycwt.significance(1.0, dt, scales, 1, alpha,
                                     significance_level=0.95, dof=dof, wavelet=madre)
    return dict(power=power, period=period, coi=coi, sig95=sig95, glob=glob,
                glob_coi=glob_coi, glob_sig=glob_sig, alpha=alpha, dentro=dentro)
 
 
def picos(periodo, espectro, banda):
    """Máximos locales del espectro dentro de la banda, ordenados por potencia."""
    m = (periodo >= banda[0]) & (periodo <= banda[1]) & np.isfinite(espectro)
    p, e = periodo[m], espectro[m]
    idx = [i for i in range(1, len(e) - 1) if e[i] > e[i - 1] and e[i] > e[i + 1]]
    return sorted([(p[i], e[i]) for i in idx], key=lambda z: -z[1])
 
 
W = ondiculas(x_std)
Wg = ondiculas(g_std)
 
print("=" * 70)
print("ANÁLISIS DE ONDÍCULAS")
print("=" * 70)
print(f"AR(1) de la serie sin tendencia: alfa = {W['alpha']:.3f}")
print(f"Periodo máximo dentro del cono de influencia: {W['coi'].max():.1f} años")
for nombre, w in [("Nivel sin tendencia", W), ("Crecimiento anual  ", Wg)]:
    pk_all = picos(w["period"], w["glob"], BANDA_CICLO)
    pk_coi = picos(w["period"], w["glob_coi"], BANDA_CICLO)
    fmt = lambda pk: ", ".join(f"{p:.1f}a" for p, _ in pk[:3]) or "ninguno"
    print(f"{nombre} | picos espectro global: {fmt(pk_all)} | sólo dentro del COI: {fmt(pk_coi)}")
    for per, _ in pk_all[:3]:
        i = np.argmin(np.abs(w["period"] - per))
        print(f"      {per:4.1f}a: potencia global / umbral 95% = {w['glob'][i] / w['glob_sig'][i]:.2f}"
              f"  ({'significativo' if w['glob'][i] > w['glob_sig'][i] else 'no signif.'};"
              f" {'dentro' if per <= w['coi'].max() else 'FUERA'} del COI)")
 
pk = picos(W["period"], W["glob_coi"], BANDA_CICLO)
if not pk:
    pk = picos(W["period"], W["glob"], BANDA_CICLO)
PERIODO = pk[0][0] if PERIODO_MANUAL is None else PERIODO_MANUAL
print(f"\n-> Periodo usado para el ciclo: {PERIODO:.1f} años ({12 * PERIODO:.0f} meses)")
 
# ===========================================================================
# 3. Componentes no observados con periodo fijo
# ===========================================================================
mod = sm.tsa.UnobservedComponents(
    y, exog=X_ao,
    level=True, stochastic_level=False,       # tendencia suave
    trend=True, stochastic_trend=True,
    cycle=True, stochastic_cycle=True,
    damped_cycle=False,                       # ciclo no amortiguado (como el REF)
    seasonal=12, stochastic_seasonal=True,    # dummies estacionales (como el REF)
    irregular=True,
)
lam = 2 * np.pi / (12 * PERIODO)
res = mod.fit_constrained({"frequency.cycle": lam}, method="powell",
                          maxiter=8000, disp=False)
print("\n" + "=" * 70)
print("COMPONENTES NO OBSERVADOS (ciclo no amortiguado, periodo fijo)")
print("=" * 70)
print(res.summary())
 
p = dict(zip(res.model.param_names, res.params))
comp = pd.DataFrame(index=y.index)
comp["serie"] = y
comp["tendencia"] = res.level.smoothed
comp["crec_anual_tendencia"] = (12 * res.trend.smoothed if TRANSFORMACION == "log"
                                else 1200 * res.trend.smoothed / res.level.smoothed)
comp["ciclo"] = res.cycle.smoothed                       # en unidades de y
se = np.sqrt(res.cycle.smoothed_cov)
# Ciclo ajustado (% sobre la tendencia). En logs ya lo es; en niveles es
# 100*C/T, el "ciclo ajustado" del REF.
esc = 1.0 if TRANSFORMACION == "log" else 100 / comp["tendencia"]
comp["ciclo_aj"] = comp["ciclo"] * esc
comp["ciclo_inf95"] = (comp["ciclo"] - 1.96 * se) * esc
comp["ciclo_sup95"] = (comp["ciclo"] + 1.96 * se) * esc
comp["estacionalidad"] = res.seasonal.smoothed
comp["outliers_2020"] = X_ao.values @ np.array([p[f"beta.{c}"] for c in X_ao.columns])
comp["irregular"] = (comp["serie"] - comp["tendencia"] - comp["ciclo"]
                     - comp["estacionalidad"] - comp["outliers_2020"])
 
# ===========================================================================
# 4. Fases del ciclo (Heath, 2012; Reloj de Ciclos de INEGI)
# ===========================================================================
# Dirección: cambio del ciclo en 3 meses (suaviza el ruido mensual).
sube = comp["ciclo_aj"].diff(3) > 0
pos = comp["ciclo_inf95"] > 0          # significativamente positivo
neg = comp["ciclo_sup95"] < 0          # significativamente negativo
comp["fase"] = np.select(
    [pos & sube, pos & ~sube, neg & ~sube, neg & sube],
    ["Expansión", "Desaceleración", "Estancamiento", "Recuperación"],
    default="No significativo",
)
comp = comp.iloc[RECORTE:]
 
amplitud = comp["ciclo_aj"].abs().mean()
print(f"\nDuración del ciclo : {PERIODO:.1f} años")
print(f"Amplitud           : {amplitud:.1f}% (promedio del |ciclo|)")
u = comp.iloc[-1]
print(f"Último dato ({comp.index[-1]:%b-%Y}): ciclo = {u['ciclo_aj']:.1f}% "
      f"[{u['ciclo_inf95']:.1f}, {u['ciclo_sup95']:.1f}] -> {u['fase']}")
print("\nMeses en cada fase:")
print(comp["fase"].value_counts().to_string())
 
comp.to_excel(f"ciclo_credito_componentes{SUF}.xlsx")
 
# ===========================================================================
# 5. Gráficas
# ===========================================================================
# 5a. Ondículas
fechas = y.index
fig = plt.figure(figsize=(12, 9))
gs = fig.add_gridspec(3, 4, height_ratios=[1, 2, 2], hspace=0.45, wspace=0.05)
 
ax0 = fig.add_subplot(gs[0, :3])
ax0.plot(fechas, x, lw=1)
ax0.axhline(0, color="k", lw=0.5)
ax0.set_title(f"Serie para ondículas: {ETIQUETA} sin tendencia lineal ni estacionalidad")
ax0.grid(alpha=0.3)
 
for fila, (w, idx_f, titulo) in enumerate([(W, fechas, "nivel sin tendencia"),
                                            (Wg, g.index, "crecimiento anual")], start=1):
    ax = fig.add_subplot(gs[fila, :3])
    lp = np.log2(w["period"])
    cf = ax.contourf(idx_f, lp, np.log2(w["power"]), levels=40, cmap="viridis", extend="both")
    ax.contour(idx_f, lp, w["sig95"], [1], colors="white", linewidths=1.2)
    ax.fill_between(idx_f, np.log2(w["coi"]), lp.max(), color="white", alpha=0.5, hatch="xx")
    ax.axhline(np.log2(PERIODO), color="red", ls="--", lw=1)
    yt = [0.25, 0.5, 1, 2, 4, 8, 16]
    ax.set_yticks(np.log2(yt)); ax.set_yticklabels(yt)
    ax.set_ylim(np.log2(w["period"].min()), np.log2(min(w["period"].max(), 20)))
    ax.invert_yaxis()
    ax.set_ylabel("Periodo (años)")
    ax.set_title(f"Espectro de potencia de ondículas — {titulo}\n"
                 "contorno blanco: significativo al 95% vs AR(1); sombreado: fuera del cono de influencia")
 
    axg = fig.add_subplot(gs[fila, 3], sharey=ax)
    axg.plot(w["glob"], lp, label="Global")
    axg.plot(w["glob_coi"], lp, label="Global (dentro COI)")
    axg.plot(w["glob_sig"], lp, "k--", lw=1, label="95% AR(1)")
    axg.axhline(np.log2(PERIODO), color="red", ls="--", lw=1)
    axg.set_xscale("log")
    axg.set_title("Espectro global")
    axg.tick_params(labelleft=False)
    axg.legend(fontsize=7, loc="lower right")
    axg.grid(alpha=0.3)
 
plt.savefig(f"ondiculas_cartera{SUF}.png", dpi=150, bbox_inches="tight")
 
# 5b. Ciclo y fases
colores = {"Expansión": "#2ca02c", "Desaceleración": "#ff7f0e",
           "Estancamiento": "#d62728", "Recuperación": "#1f77b4",
           "No significativo": "#ffffff"}
fig, ax = plt.subplots(3, 1, figsize=(11, 10), sharex=True,
                       gridspec_kw={"height_ratios": [2, 1, 2]})
ax[0].plot(comp["serie"], lw=1, label="Serie")
ax[0].plot(comp["tendencia"], lw=2, label="Tendencia")
ax[0].set_title(ETIQUETA); ax[0].legend()
 
ax[1].plot(comp["crec_anual_tendencia"], color="C1")
ax[1].axhline(0, color="k", lw=0.5)
ax[1].set_title("Crecimiento anual de la tendencia (%)")
 
for f, c in colores.items():
    if f == "No significativo":
        continue
    m = comp["fase"] == f
    ax[2].fill_between(comp.index, 0, 1, where=m, color=c, alpha=0.25,
                       transform=ax[2].get_xaxis_transform(), step="mid", label=f)
ax[2].plot(comp["ciclo_aj"], color="k", lw=1.5)
ax[2].fill_between(comp.index, comp["ciclo_inf95"], comp["ciclo_sup95"], color="gray", alpha=0.3)
ax[2].axhline(0, color="k", lw=0.5)
ax[2].set_title(f"Ciclo de crédito (% sobre la tendencia), periodo = {PERIODO:.1f} años, y fases")
ax[2].legend(ncol=4, fontsize=8, loc="lower left")
for a in ax:
    a.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(f"ciclo_credito_fases{SUF}.png", dpi=150)