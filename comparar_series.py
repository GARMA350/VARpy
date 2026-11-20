"""
Compara la descomposición (tendencia, ciclo, estacionalidad, irregular) de
dos series de cartera: la cartera vigente real y la serie CB del REF.
 
Corre ciclo_credito_ondiculas.py para cada serie (en logs), con el periodo de
las ondículas y con el periodo de 9 años del REF, y genera:
  comparacion_series.png, comparacion_ondiculas.png, comparacion_series.xlsx
 
Uso:  python comparar_series.py CarteraDeflactada.xlsx
"""
import sys
import io
import os
import runpy
import contextlib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
 
ARCHIVO = sys.argv[1] if len(sys.argv) > 1 else "CarteraDeflactada.xlsx"
SERIES = {"Vigente": "1", "CB (REF)": "CB"}
COLORES = {"Vigente": "C0", "CB (REF)": "C3"}
 
 
def correr(columna, periodo=None):
    """Ejecuta el script principal y regresa sus variables."""
    argv0, env0 = sys.argv, os.environ.get("PERIODO")
    sys.argv = ["ciclo_credito_ondiculas.py", ARCHIVO, "log", columna]
    if periodo:
        os.environ["PERIODO"] = str(periodo)
    else:
        os.environ.pop("PERIODO", None)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            g = runpy.run_path("ciclo_credito_ondiculas.py", run_name="__main__")
    finally:
        sys.argv = argv0
        if env0 is None:
            os.environ.pop("PERIODO", None)
        else:
            os.environ["PERIODO"] = env0
    plt.close("all")
    return g
 
 
R = {n: correr(c) for n, c in SERIES.items()}            # periodo de ondículas
R9 = {n: correr(c, 9) for n, c in SERIES.items()}        # periodo del REF
 
# ---------------------------------------------------------------------------
# Tabla resumen
# ---------------------------------------------------------------------------
filas = []
for n in SERIES:
    for etiqueta, g in [("ondículas", R[n]), ("REF: 9 años", R9[n])]:
        c, res = g["comp"], g["res"]
        p = dict(zip(res.model.param_names, res.params))
        u = c.iloc[-1]
        filas.append({
            "Serie": n, "Periodo": etiqueta,
            "Periodo (años)": round(g["PERIODO"], 1),
            "Log-verosimilitud": round(res.llf, 1),
            "Ljung-Box p (12)": round(res.test_serial_correlation("ljungbox", lags=12)[0, 1, -1], 2),
            "Amplitud (%)": round(c["ciclo_aj"].abs().mean(), 1),
            "Desv. est. ciclo (%)": round(c["ciclo_aj"].std(), 1),
            "Rango estacional (%)": round(c["estacionalidad"].iloc[-12:].max()
                                          - c["estacionalidad"].iloc[-12:].min(), 2),
            "sigma2 irregular": f"{p['sigma2.irregular']:.1e}",
            "Crec. tendencia último (%)": round(u["crec_anual_tendencia"], 1),
            f"Ciclo {c.index[-1]:%b-%Y} (%)": f"{u['ciclo_aj']:.1f} [{u['ciclo_inf95']:.1f}, {u['ciclo_sup95']:.1f}]",
            "Fase actual": u["fase"],
            "Meses con fase significativa": int((c["fase"] != "No significativo").sum()),
        })
tabla = pd.DataFrame(filas)
 
v, b = R["Vigente"]["comp"], R["CB (REF)"]["comp"]
v9, b9 = R9["Vigente"]["comp"], R9["CB (REF)"]["comp"]
corr = pd.DataFrame({
    "Componente": ["Ciclo (ondículas)", "Ciclo (9 años)", "Crec. de la tendencia", "Estacionalidad"],
    "Correlación Vigente vs CB": [v["ciclo_aj"].corr(b["ciclo_aj"]), v9["ciclo_aj"].corr(b9["ciclo_aj"]),
                                  v["crec_anual_tendencia"].corr(b["crec_anual_tendencia"]),
                                  v["estacionalidad"].corr(b["estacionalidad"])],
}).round(3)
 
pd.set_option("display.width", 250, "display.max_columns", 30)
print(tabla.T.to_string(header=False))
print()
print(corr.to_string(index=False))
 
with pd.ExcelWriter("comparacion_series.xlsx") as xw:
    tabla.to_excel(xw, "Resumen", index=False)
    corr.to_excel(xw, "Correlaciones", index=False)
    for n in SERIES:
        R[n]["comp"].to_excel(xw, f"{n[:8]} ondiculas")
        R9[n]["comp"].to_excel(xw, f"{n[:8]} 9 años")
 
# ---------------------------------------------------------------------------
# Gráfica de componentes
# ---------------------------------------------------------------------------
fig, ax = plt.subplots(6, 1, figsize=(11, 18), sharex=True)
for n in SERIES:
    c, c9, col = R[n]["comp"], R9[n]["comp"], COLORES[n]
    s = R[n]["s"]
    ax[0].plot(100 * s / s.iloc[0], color=col, label=n)
    ax[1].plot(c["crec_anual_tendencia"], color=col, label=n)
    ax[2].plot(c["ciclo_aj"], color=col, label=f"{n} ({R[n]['PERIODO']:.1f} años)")
    ax[2].fill_between(c.index, c["ciclo_inf95"], c["ciclo_sup95"], color=col, alpha=0.12)
    ax[3].plot(c9["ciclo_aj"], color=col, label=f"{n} (9 años)")
    ax[3].fill_between(c9.index, c9["ciclo_inf95"], c9["ciclo_sup95"], color=col, alpha=0.12)
    ax[4].plot(c["estacionalidad"], color=col, lw=1, label=n)
    ax[5].plot(c["irregular"], color=col, lw=1, label=n)
ax[0].set_title("Serie real (índice, inicio = 100)")
ax[1].set_title("Crecimiento anual de la tendencia (%)")
ax[2].set_title("Ciclo (% sobre la tendencia) — periodo de las ondículas, bandas 95%")
ax[3].set_title("Ciclo (% sobre la tendencia) — periodo de 9 años del REF, bandas 95%")
ax[4].set_title("Estacionalidad (%)")
ax[5].set_title("Irregular / error de medición (%)")
for a in ax:
    a.axhline(0, color="k", lw=0.5) if a is not ax[0] else None
    a.grid(alpha=0.3)
    a.legend(fontsize=8, loc="upper right")
plt.tight_layout()
plt.savefig("comparacion_series.png", dpi=150)
 
# ---------------------------------------------------------------------------
# Espectros globales de ondículas
# ---------------------------------------------------------------------------
fig, ax = plt.subplots(1, 2, figsize=(11, 5), sharey=True)
for k, (clave, tit) in enumerate([("W", "Nivel sin tendencia"), ("Wg", "Crecimiento anual")]):
    for n in SERIES:
        w = R[n][clave]
        ax[k].plot(w["period"], w["glob"] / w["glob_sig"], color=COLORES[n], label=n)
    ax[k].axhline(1, color="k", ls="--", lw=1, label="Umbral 95% (AR(1))")
    ax[k].axvspan(R[n]["W"]["coi"].max(), 20, color="gray", alpha=0.15, label="Fuera del COI")
    ax[k].set_xscale("log"); ax[k].set_xlim(0.5, 20)
    ax[k].set_xticks([0.5, 1, 2, 4, 8, 16]); ax[k].set_xticklabels([0.5, 1, 2, 4, 8, 16])
    ax[k].set_xlabel("Periodo (años)"); ax[k].set_title(f"Espectro global / umbral 95% — {tit}")
    ax[k].grid(alpha=0.3); ax[k].legend(fontsize=8)
ax[0].set_ylabel("Potencia relativa al umbral (>1 = significativo)")
plt.tight_layout()
plt.savefig("comparacion_ondiculas.png", dpi=150)