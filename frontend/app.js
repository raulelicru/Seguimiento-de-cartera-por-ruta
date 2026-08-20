/* Tablero compartido de seguimiento de cartera por ruta. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const dinero = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" });
const entero = new Intl.NumberFormat("es-MX");

let estadoActual = null;
let usuario = null;

// ---------- utilidades ----------
const esc = (v) =>
  String(v === null || v === undefined ? "" : v).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
const n = (v) => (v === null || v === undefined ? "—" : entero.format(v));
const m = (v) => (v === null || v === undefined ? "—" : dinero.format(v));
const p = (v) => (v === null || v === undefined ? "—" : `${v.toFixed(2)}%`);

function avisar(mensaje, tipo = "info") {
  const div = document.createElement("div");
  div.className = `aviso aviso-${tipo}`;
  div.textContent = mensaje;
  $("#avisos").appendChild(div);
  setTimeout(() => div.remove(), tipo === "error" ? 9000 : 4500);
}

async function api(ruta, opciones = {}) {
  const respuesta = await fetch(ruta, { credentials: "same-origin", ...opciones });
  if (respuesta.status === 401) {
    mostrarLogin();
    throw new Error("Sesión expirada. Iniciar sesión de nuevo.");
  }
  const tipo = respuesta.headers.get("content-type") || "";
  const cuerpo = tipo.includes("application/json") ? await respuesta.json() : await respuesta.text();
  if (!respuesta.ok) {
    const mensaje = (cuerpo && (cuerpo.error || cuerpo.detail)) || `Error ${respuesta.status}`;
    throw new Error(typeof mensaje === "string" ? mensaje : JSON.stringify(mensaje));
  }
  return cuerpo;
}

// ---------- sesión ----------
function mostrarLogin() {
  $("#app").classList.add("oculto");
  $("#pantalla-login").classList.remove("oculto");
}

async function iniciar() {
  try {
    usuario = await api("/api/auth/yo");
  } catch {
    mostrarLogin();
    return;
  }
  $("#pantalla-login").classList.add("oculto");
  $("#app").classList.remove("oculto");
  $("#usuario-actual").textContent = `${usuario.usuario} · ${usuario.rol}`;
  document.querySelectorAll(".solo-admin").forEach((el) => el.classList.toggle("oculto", usuario.rol !== "ADMIN"));
  await refrescarEstado();
  await cargarGeneral();
}

$("#form-login").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const datos = Object.fromEntries(new FormData(evento.target));
  try {
    await api("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(datos),
    });
    $("#error-login").classList.add("oculto");
    evento.target.reset();
    await iniciar();
  } catch (error) {
    $("#error-login").textContent = error.message;
    $("#error-login").classList.remove("oculto");
  }
});

$("#btn-salir").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" }).catch(() => {});
  location.reload();
});

// ---------- estado / progreso ----------
async function refrescarEstado() {
  estadoActual = await api("/api/estado");
  const origen = estadoActual.campania_origen;
  const actual = estadoActual.campania_actual;
  $("#linea-campanias").textContent = origen
    ? `Origen: ${origen.nombre} (${entero.format(origen.cuentas)} cuentas, ${origen.total_rutas} rutas) · Actual: ${
        actual ? actual.nombre : "sin definir"
      }`
    : "Sin campaña de origen cargada";

  const completo = estadoActual.progreso.completo;
  const etiqueta = $("#etiqueta-estado");
  etiqueta.textContent = estadoActual.estado_general;
  etiqueta.className = `etiqueta ${completo ? "etiqueta-cerrada" : "etiqueta-parcial"}`;

  const prog = estadoActual.progreso;
  $("#barra-progreso").innerHTML =
    `<strong>Rutas cerradas: ${prog.cerradas} de ${prog.total_rutas}</strong>` +
    prog.rutas_esperadas
      .map(
        (r) =>
          `<span class="chip-ruta ${prog.rutas_cerradas.includes(r) ? "chip-cerrada" : "chip-pendiente"}">Ruta ${r}${
            prog.rutas_cerradas.includes(r) ? " ✓" : ""
          }</span>`
      )
      .join("") +
    (prog.total_rutas ? "" : '<span class="apagado">Cargar la campaña de origen para ver el avance.</span>');

  const selector = $("#selector-ruta");
  const previa = selector.value;
  selector.innerHTML = prog.rutas_cerradas.map((r) => `<option value="${r}">Ruta ${r}</option>`).join("");
  if (prog.rutas_cerradas.includes(Number(previa))) selector.value = previa;

  $("#btn-cerrar-campania").disabled = !completo || usuario.rol !== "ADMIN";
  if (origen) $("#form-origen").nombre.placeholder = origen.nombre;
  if (actual) $("#form-actual").nombre.value = actual.nombre;
}

// ---------- pestañas ----------
document.querySelectorAll(".pestana").forEach((boton) => {
  boton.addEventListener("click", async () => {
    document.querySelectorAll(".pestana").forEach((b) => b.classList.remove("activa"));
    boton.classList.add("activa");
    document.querySelectorAll(".vista").forEach((v) => v.classList.add("oculto"));
    $(`#vista-${boton.dataset.vista}`).classList.remove("oculto");
    if (boton.dataset.vista === "general") await cargarGeneral();
    if (boton.dataset.vista === "ruta") await cargarRuta();
    if (boton.dataset.vista === "auditoria") await cargarAuditoria();
    if (boton.dataset.vista === "configuracion") await cargarUsuarios();
  });
});

// ---------- render de reportes ----------
function tarjeta(etiqueta, valor, extra, clase = "") {
  return `<div class="dato ${clase}">
      <div class="etiqueta-dato">${esc(etiqueta)}</div>
      <div class="valor">${valor}</div>
      <div class="extra">${extra || "&nbsp;"}</div>
    </div>`;
}

function seccion(titulo, cuerpo, extra = "") {
  return `<section class="seccion"><h3><span>${esc(titulo)}</span>${extra}</h3>${cuerpo}</section>`;
}

function tabla(cabeceras, filas, pie) {
  return `<div class="desbordable"><table>
    <thead><tr>${cabeceras.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${filas.map((f) => `<tr>${f.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody>
    ${pie ? `<tfoot><tr>${pie.map((c) => `<td>${c}</td>`).join("")}</tr></tfoot>` : ""}
  </table></div>`;
}

function validacion(bloque) {
  const clase = bloque.ok ? "ok" : "error";
  const icono = bloque.ok ? "✔" : "✘";
  return `<div class="validacion ${clase}">${icono} ${esc(bloque.formula)} → diferencia = ${bloque.diferencia}</div>`;
}

function bloqueado(texto) {
  return `<div class="bloqueado">🔒 ${esc(texto)}</div>`;
}

function renderResumen(r) {
  const res = r.resumen;
  const avance = r.progreso
    ? `${r.progreso.cerradas} de ${r.progreso.total_rutas} rutas cerradas` +
      (r.progreso.rutas_faltantes && r.progreso.rutas_faltantes.length
        ? ` · faltan ${r.progreso.rutas_faltantes.join(", ")}`
        : "")
    : "";
  const tarjetas = [
    tarjeta("Total en origen", n(res.total.cuentas), m(res.total.saldo)),
    tarjeta("Continúan", n(res.continuan.cuentas), `${p(res.continuan.pct)} · ${m(res.continuan.saldo)}`, "verde"),
    tarjeta("Nuevas", n(res.nuevas.cuentas), m(res.nuevas.saldo), "verde"),
  ];
  if (r.completo) {
    tarjetas.push(
      tarjeta("Pagaron", n(res.pagaron.cuentas), `${p(res.pagaron.pct)} · ${m(res.pagaron.saldo)}`, "verde"),
      tarjeta(
        "Retiradas sin pago",
        n(res.retiradas_sin_pago.cuentas),
        `${p(res.retiradas_sin_pago.pct)} · ${m(res.retiradas_sin_pago.saldo)}`,
        "rojo"
      ),
      tarjeta("Total que no pasan", n(res.total_no_pasan.cuentas), p(res.total_no_pasan.pct), "rojo")
    );
  } else {
    tarjetas.push(
      tarjeta("Pendientes", n(res.pendientes.cuentas), `${p(res.pendientes.pct)} · faltan rutas por cerrar`, "ambar")
    );
  }
  const nota = r.completo
    ? ""
    : bloqueado(
        `Resultados parciales (${avance}). Lo que todavía no aparece se marca como PENDIENTE, nunca como pagado ni como salida sin pago.`
      );
  return seccion(
    "Resumen General",
    `${nota}<div class="tarjetas">${tarjetas.join("")}</div>${validacion(res.validacion)}`,
    `<span class="etiqueta ${r.completo ? "etiqueta-cerrada" : "etiqueta-parcial"}">${esc(r.estado)}</span>`
  );
}

function renderTemporalidad(r) {
  if (!r.retiradas_por_temporalidad) {
    return seccion("Retiradas sin pago por temporalidad", bloqueado("Se desbloquea cuando cierran todas las rutas."));
  }
  const filas = r.retiradas_por_temporalidad.map((f) => [
    esc(f.temporalidad),
    n(f.cuentas),
    p(f.pct_de_retiradas),
    m(f.saldo),
    n(f.total_temporalidad),
    p(f.pct_de_temporalidad),
  ]);
  const totales = r.retiradas_por_temporalidad.reduce(
    (acc, f) => ({
      cuentas: acc.cuentas + f.cuentas,
      saldo: acc.saldo + f.saldo,
      universo: acc.universo + f.total_temporalidad,
    }),
    { cuentas: 0, saldo: 0, universo: 0 }
  );
  return seccion(
    "Retiradas sin pago por temporalidad",
    tabla(
      ["Temporalidad", "Retiradas", "% de retiradas", "Saldo", "Total en origen", "% de esa temporalidad"],
      filas,
      ["TOTAL", n(totales.cuentas), p(100), m(totales.saldo), n(totales.universo), ""]
    )
  );
}

function renderPagoParcial(r) {
  const pp = r.pago_parcial;
  const cuerpo =
    `<div class="tarjetas">
      ${tarjeta("Cuentas con abono parcial", n(pp.cuentas), `${p(pp.pct_de_continuan)} de las que continúan`, "ambar")}
      ${tarjeta("Monto abonado", m(pp.pago), "en la campaña de origen")}
      ${tarjeta("Saldo en origen", m(pp.saldo_origen), "")}
      ${tarjeta("Saldo actual", m(pp.saldo_actual), "sigue en cobranza")}
    </div>` +
    (pp.cuentas
      ? tabla(
          ["NoDama", "División", "Zona", "Morosidad origen", "Saldo origen", "Pago", "Morosidad actual", "Saldo actual"],
          r.detalle_pago_parcial.map((f) => [
            esc(f.nodama),
            esc(f.division),
            n(f.zona),
            esc(f.morosidad_origen),
            m(f.saldo_origen),
            m(f.pago),
            esc(f.morosidad_actual),
            m(f.saldo_actual),
          ])
        )
      : '<p class="apagado">Ninguna cuenta que continúa registró abono parcial en esta comparación.</p>');
  return seccion("Pago parcial dentro de Continúan", cuerpo);
}

function renderMora3(r) {
  const m3 = r.mora3;
  const tarjetas = [
    tarjeta("Total Mora 3 en origen", n(m3.total.cuentas), m(m3.total.saldo)),
    tarjeta("MORA 3 – CONTINÚA", n(m3.continuan.cuentas), `${p(m3.continuan.pct)} · ${m(m3.continuan.saldo)}`, "verde"),
    tarjeta("Nuevas que entran en Mora 3", n(m3.nuevas.cuentas), `${m(m3.nuevas.saldo)} · fuera del universo de origen`, "ambar"),
  ];
  if (r.completo) {
    tarjetas.push(
      tarjeta(
        "MORA 3 – RETIRADA POR PAGO",
        n(m3.retiradas_por_pago.cuentas),
        `${p(m3.retiradas_por_pago.pct)} · ${m(m3.retiradas_por_pago.saldo)}`,
        "verde"
      ),
      tarjeta(
        "MORA 3 – SALIDA DE ASIGNACIÓN",
        n(m3.salida_de_asignacion.cuentas),
        `${p(m3.salida_de_asignacion.pct)} · ${m(m3.salida_de_asignacion.saldo)}`,
        "rojo"
      ),
      tarjeta("% de recuperación Mora 3", p(m3.pct_recuperacion), "varía mucho entre rutas")
    );
  } else {
    tarjetas.push(tarjeta("MORA 3 – PENDIENTE", n(m3.pendientes.cuentas), p(m3.pendientes.pct), "ambar"));
  }
  return seccion("Resumen Mora 3 (reportado aparte)", `<div class="tarjetas">${tarjetas.join("")}</div>${validacion(m3.validacion)}`);
}

function renderMonetario(r) {
  return seccion(
    "Análisis monetario",
    tabla(
      ["Concepto", "Cuentas", "Saldo", "Saldo tomado de"],
      r.analisis_monetario.map((f) => [esc(f.concepto), n(f.cuentas), m(f.saldo), `Campaña ${esc(f.base_saldo)}`])
    )
  );
}

function renderAgrupado(r, clave, titulo, etiqueta) {
  const filas = r[clave];
  if (!filas) return "";
  const cuerpo = tabla(
    [
      etiqueta,
      "Total",
      "Saldo total",
      "Continúan",
      "% cont.",
      "Nuevas",
      r.completo ? "Pagaron" : "Pendientes",
      "Retiradas s/pago",
      "Saldo retiradas",
      "Mora 3",
      "M3 continúan",
      "M3 pago",
      "M3 salida",
      "Dif.",
    ],
    filas.map((f) => [
      f.grupo === null ? "(sin dato)" : esc(f.grupo),
      n(f.total),
      m(f.saldo_total),
      n(f.continuan),
      p(f.pct_continuan),
      n(f.nuevas),
      r.completo ? n(f.pagaron) : n(f.pendientes),
      n(f.retiradas),
      m(f.saldo_retiradas),
      n(f.mora3_total),
      n(f.mora3_continuan),
      n(f.mora3_pago),
      n(f.mora3_salida),
      `<span class="${f.validacion === 0 ? "ok" : "error"}">${f.validacion}</span>`,
    ])
  );
  return seccion(titulo, cuerpo);
}

function renderRankings(r) {
  if (r.tipo !== "GENERAL") return "";
  if (!r.rankings) {
    return seccion("Rankings", bloqueado("Se desbloquean cuando cierran todas las rutas."));
  }
  const cuerpo =
    "<h4>Top 10 rutas con mayor recuperación</h4>" +
    tabla(
      ["#", "Ruta", "Cuentas que pagaron", "Saldo recuperado", "Total ruta", "%"],
      r.rankings.top_rutas_recuperacion.map((f) => [f.posicion, esc(f.ruta), n(f.cuentas), m(f.saldo), n(f.total), p(f.pct)])
    ) +
    "<h4>Top 10 zonas con mayor salida sin pago</h4>" +
    tabla(
      ["#", "Zona", "Retiradas sin pago", "Saldo perdido", "Total zona", "%"],
      r.rankings.top_zonas_salida_sin_pago.map((f) => [
        f.posicion,
        f.zona === null ? "(sin dato)" : esc(f.zona),
        n(f.cuentas),
        m(f.saldo),
        n(f.total),
        p(f.pct),
      ])
    );
  return seccion("Rankings", cuerpo);
}

function renderDetalleRetiradas(r) {
  if (!r.detalle_retiradas) {
    return seccion("Detalle — Retiradas sin pago", bloqueado("Se desbloquea cuando cierran todas las rutas."));
  }
  if (!r.detalle_retiradas.length) {
    return seccion("Detalle — Retiradas sin pago", '<p class="apagado">Sin retiradas sin pago en esta comparación (0 cuentas).</p>');
  }
  const total = r.detalle_retiradas.reduce((acc, f) => acc + f.saldo, 0);
  return seccion(
    "Detalle — Retiradas sin pago",
    tabla(
      ["NoDama", "División", "Zona", "Periodo", "Saldo", "Morosidad", "¿Mora 3?"],
      r.detalle_retiradas.map((f) => [
        esc(f.nodama),
        esc(f.division),
        n(f.zona),
        esc(f.periodo),
        m(f.saldo),
        esc(f.morosidad),
        f.es_mora3 ? "Sí" : "No",
      ]),
      [`TOTAL: ${n(r.detalle_retiradas.length)} cuentas`, "", "", "", m(total), "", ""]
    )
  );
}

function renderAdvertencias(r) {
  if (!r.advertencias.length) return "";
  return seccion(
    `Advertencias de calidad de datos (${r.advertencias.length})`,
    r.advertencias
      .map(
        (a) =>
          `<div class="aviso-calidad"><strong>${esc(a.tipo)}</strong> — ${esc(a.mensaje)}
           <div class="detalle">${esc(JSON.stringify(a.detalle))}</div></div>`
      )
      .join("")
  );
}

function renderReporte(r) {
  return [
    renderResumen(r),
    renderTemporalidad(r),
    renderPagoParcial(r),
    renderMora3(r),
    renderMonetario(r),
    renderAgrupado(r, "por_zona", "Por Zona", "Zona"),
    renderAgrupado(r, "por_ruta", "Por Ruta", "Ruta"),
    renderRankings(r),
    renderDetalleRetiradas(r),
    renderAdvertencias(r),
  ].join("");
}

// ---------- carga de vistas ----------
async function cargarGeneral() {
  const contenedor = $("#contenido-general");
  contenedor.innerHTML = '<p class="apagado">Calculando…</p>';
  try {
    const reporte = await api("/api/reportes/general");
    contenedor.innerHTML = renderReporte(reporte);
    $("#btn-excel-general").disabled = false;
  } catch (error) {
    contenedor.innerHTML = `<div class="tarjeta"><p class="error">${esc(error.message)}</p></div>`;
    $("#btn-excel-general").disabled = true;
  }
}

async function cargarRuta() {
  const ruta = $("#selector-ruta").value;
  const contenedor = $("#contenido-ruta");
  if (!ruta) {
    contenedor.innerHTML = '<div class="tarjeta"><p class="apagado">Todavía no hay ninguna ruta cerrada.</p></div>';
    $("#btn-excel-ruta").disabled = true;
    return;
  }
  contenedor.innerHTML = '<p class="apagado">Calculando…</p>';
  try {
    contenedor.innerHTML = renderReporte(await api(`/api/reportes/ruta/${ruta}`));
    $("#btn-excel-ruta").disabled = false;
  } catch (error) {
    contenedor.innerHTML = `<div class="tarjeta"><p class="error">${esc(error.message)}</p></div>`;
    $("#btn-excel-ruta").disabled = true;
  }
}

$("#selector-ruta").addEventListener("change", cargarRuta);
$("#btn-excel-ruta").addEventListener("click", () => {
  const ruta = $("#selector-ruta").value;
  if (ruta) location.href = `/api/reportes/ruta/${ruta}/excel`;
});
$("#btn-excel-general").addEventListener("click", () => (location.href = "/api/reportes/general/excel"));

// ---------- formularios ----------
function resumenDeCarga(datos) {
  const advertencias = (datos.advertencias || [])
    .map((a) => `<div class="aviso-calidad"><strong>${esc(a.tipo)}</strong> — ${esc(a.mensaje)}</div>`)
    .join("");
  const columnas = Object.entries(datos.columnas_detectadas || {})
    .map(([campo, encabezado]) => `${esc(campo)} ← "${esc(encabezado)}"`)
    .join(" · ");
  return `<div class="tarjeta">
      <p class="ok"><strong>Archivo procesado.</strong> ${n(datos.registros)} registros · ${n(datos.cuentas)} cuentas
      ${datos.filas_ignoradas ? `· ${n(datos.filas_ignoradas)} filas vacías ignoradas` : ""}</p>
      <p class="apagado pequeno">Columnas identificadas: ${columnas}
      ${(datos.columnas_ignoradas || []).length ? ` · ignoradas: ${esc(datos.columnas_ignoradas.join(", "))}` : ""}</p>
      ${advertencias}
    </div>`;
}

$("#form-ruta").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const boton = evento.target.querySelector("button");
  boton.disabled = true;
  try {
    const datos = await api("/api/rutas", { method: "POST", body: new FormData(evento.target) });
    $("#resultado-subida").innerHTML = resumenDeCarga(datos);
    avisar(`Ruta ${datos.ruta} ${datos.reemplazo ? "reemplazada" : "cerrada"}: reporte listo.`, "ok");
    evento.target.reset();
    await refrescarEstado();
    $("#selector-ruta").value = datos.ruta;
    await cargarRuta();
    await cargarGeneral();
  } catch (error) {
    $("#resultado-subida").innerHTML = `<div class="tarjeta"><p class="error">${esc(error.message)}</p></div>`;
    avisar(error.message, "error");
  } finally {
    boton.disabled = false;
  }
});

$("#form-origen").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const formulario = new FormData(evento.target);
  formulario.set("reemplazar", evento.target.reemplazar.checked ? "true" : "false");
  try {
    const datos = await api("/api/campania/origen", { method: "POST", body: formulario });
    $("#resultado-origen").innerHTML =
      resumenDeCarga(datos) +
      `<p class="ok">Se detectaron ${datos.total_rutas} rutas: ${datos.rutas.join(", ")}. El Reporte General se
       desbloqueará cuando todas cierren.</p>`;
    avisar("Campaña de origen cargada.", "ok");
    await refrescarEstado();
  } catch (error) {
    $("#resultado-origen").innerHTML = `<div class="tarjeta"><p class="error">${esc(error.message)}</p></div>`;
    avisar(error.message, "error");
  }
});

$("#form-actual").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  try {
    await api("/api/campania/actual", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nombre: evento.target.nombre.value }),
    });
    avisar("Campaña actual guardada.", "ok");
    await refrescarEstado();
  } catch (error) {
    avisar(error.message, "error");
  }
});

$("#btn-cerrar-campania").addEventListener("click", async () => {
  if (!confirm("Se fusionarán todas las rutas subidas y pasarán a ser la nueva campaña de origen. ¿Continuar?")) return;
  try {
    const datos = await api("/api/campania/cerrar", { method: "POST" });
    $("#resultado-cierre").innerHTML = `<p class="ok">Campaña cerrada. Nueva campaña de origen:
      <strong>${esc(datos.nueva_campania_origen)}</strong> (rutas ${datos.rutas.join(", ")}).</p>`;
    avisar("Campaña cerrada.", "ok");
    await refrescarEstado();
    await cargarGeneral();
  } catch (error) {
    avisar(error.message, "error");
  }
});

$("#form-password").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  try {
    await api("/api/auth/password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(evento.target))),
    });
    evento.target.reset();
    avisar("Contraseña actualizada.", "ok");
  } catch (error) {
    avisar(error.message, "error");
  }
});

$("#form-usuario").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  try {
    await api("/api/usuarios", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(evento.target))),
    });
    evento.target.reset();
    avisar("Usuario dado de alta.", "ok");
    await cargarUsuarios();
  } catch (error) {
    avisar(error.message, "error");
  }
});

async function cargarUsuarios() {
  if (!usuario || usuario.rol !== "ADMIN") return;
  try {
    const usuarios = await api("/api/usuarios");
    $("#tabla-usuarios").innerHTML = tabla(
      ["Usuario", "Nombre", "Rol", "Activo", "Último acceso"],
      usuarios.map((u) => [esc(u.usuario), esc(u.nombre), esc(u.rol), u.activo ? "Sí" : "No", esc(u.ultimo_acceso || "—")])
    );
  } catch (error) {
    $("#tabla-usuarios").innerHTML = `<p class="error">${esc(error.message)}</p>`;
  }
}

async function cargarAuditoria() {
  try {
    const bitacora = await api("/api/auditoria?limite=300");
    $("#tabla-auditoria").innerHTML = tabla(
      ["Fecha (UTC)", "Usuario", "Acción", "Detalle", "IP"],
      bitacora.map((f) => [esc(f.ts), esc(f.usuario), esc(f.accion), esc(f.detalle), esc(f.ip)])
    );
  } catch (error) {
    $("#tabla-auditoria").innerHTML = `<p class="error">${esc(error.message)}</p>`;
  }
}

iniciar();
