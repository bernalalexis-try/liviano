const ICONOS = {
  casa: '<path d="M3 11l9-7 9 7M6 9.5V20h12V9.5M10 20v-6h4v6"/>',
  juego: '<rect x="2" y="7" width="20" height="11" rx="5.5"/><path d="M7 10.5v4M5 12.5h4M15.5 11.5h.01M18 14h.01"/>',
  actualizar: '<path d="M20 12a8 8 0 1 1-2.5-5.8M20 3v4.5h-4.5"/>',
  cola: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  disco: '<rect x="3" y="7" width="18" height="10" rx="2"/><path d="M7 13h5M17 13h.01"/>',
  volver: '<path d="M8 4L4 8l4 4M4 8h10a6 6 0 0 1 0 12H8"/>',
  reloj: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
  ajuste: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  ayuda: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01"/>',
  apretar: '<path d="M6 3l6 5 6-5M6 21l6-5 6 5M5 12h14"/>',
  listo: '<path d="M5 12.5l5 5L20 7"/>',
};

const SECCIONES = [
  ["inicio", "casa", "Inicio"],
  ["biblioteca", "juego", "Biblioteca"],
  ["actualizaciones", "actualizar", "Actualizaciones"],
  ["cola", "cola", "Cola"],
  ["discos", "disco", "Discos"],
  ["descomprimir", "volver", "Descomprimir"],
  ["actividad", "reloj", "Actividad"],
  null,
  ["ayuda", "ayuda", "Cómo funciona"],
  ["ajustes", "ajuste", "Ajustes"],
];

const COLORES = ["#59616f", "#7b5a3a", "#a83a44", "#8a5fa8", "#a04b79", "#3f7d63", "#3c78a8", "#4d7a3c"];
const GB = 2 ** 30;
const MB = 2 ** 20;

const $ = (id) => document.getElementById(id);
const menu = $("menu");
const main = $("principal");

let estado = null;
let progreso = null;
let vista = "inicio";
let elegido = null;
let marcados = new Set();
let filtro = { texto: "", disco: "", estado: "", orden: "ahorro" };
let reloj = 0;
let conectado = true;
let medida = null;
let apretado = false;
let pendiente = false;
const sinTapa = new Set();

const limpio = (texto) =>
  String(texto).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const numero = (valor, decimales) =>
  valor.toLocaleString("es-AR", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
const tamano = (bytes) =>
  bytes < GB ? `${numero(Math.round(bytes / MB), 0)} MB` : `${numero(bytes / GB, 1)} GB`;
const porcentaje = (parte, total) => {
  const valor = total ? (100 * parte) / total : 0;
  return `${numero(valor, valor > 0 && valor < 10 ? 1 : 0)}%`;
};
const duracion = (segundos) => {
  const minutos = Math.max(1, Math.round(segundos / 60));
  const horas = Math.floor(minutos / 60);
  return [horas && `${horas} h`, minutos % 60 && `${minutos % 60} min`].filter(Boolean).join(" ");
};
const fecha = (segundos) =>
  new Date(segundos * 1000).toLocaleString("es-AR", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
const suma = (lista, campo) => lista.reduce((total, x) => total + x[campo], 0);
// Para buscar: sin tildes, mayúsculas ni signos como ™.
const simple = (texto) =>
  texto.normalize("NFD").replace(/[\p{M}™®©]/gu, "").toLowerCase().trim();
const icono = (nombre) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONOS[nombre]}</svg>`;

const enCola = (juego) => progreso.cola.some((t) => t.id === juego.id);
const buscar = (id) => estado.juegos.find((j) => j.id === id);
const sePuedeComprimir = (juego) =>
  juego.apto && !["si", "sin"].includes(juego.estado) && !enCola(juego);
const marcadosValidos = () =>
  estado.juegos.filter((j) => marcados.has(j.id) && sePuedeComprimir(j)).map((j) => j.id);
const ahorro = (juego) => (juego.estado === "si" ? juego.ahorrado : juego.ahorrado + juego.potencial);
const recomendados = () =>
  estado.juegos.filter((j) => j.conviene && !enCola(j)).sort((a, b) => b.potencial - a.potencial);
const comprimidos = () => estado.juegos.filter((j) => j.ahorrado > 0);
const cambiados = () => estado.juegos.filter((j) => j.nuevo > 0);
const porRecomprimir = () => cambiados().filter((j) => !enCola(j));

function situacion(juego) {
  if (enCola(juego)) return "En la cola";
  if (juego.estado === "sin") return "Sin analizar";
  if (!juego.apto) return "No compatible";
  if (juego.estado === "si") return "Comprimido";
  if (juego.estado === "parte") return "En parte";
  return juego.conviene ? "Conviene" : "No conviene";
}

function tapa(juego, clase = "") {
  const iniciales = juego.nombre
    .replace(/[^\p{L}\p{N} ]/gu, "").trim().split(/\s+/).slice(0, 2)
    .map((palabra) => [...palabra][0] || "").join("");
  const color = COLORES[Number(juego.id) % COLORES.length];
  return `<span class="tapa ${clase}" style="background:${color}" aria-hidden="true">${limpio(iniciales)}${sinTapa.has(juego.id) ? "" : `<img src="/tapa/${juego.id}" alt="">`}</span>`;
}

const boton = (accion, texto, clase = "", apagado = false) =>
  `<button class="b ${clase}" data-accion="${accion}" ${apagado ? "disabled" : ""}>${texto}</button>`;
const cabecera = (titulo, detalle, botones = "") =>
  `<div class="cab"><div><h1>${titulo}</h1><p>${detalle}</p></div><div class="fila">${botones}</div></div>`;
const dato = (dibujo, valor, texto) =>
  `<div class="t n">${icono(dibujo)}<div><strong>${valor}</strong><span>${texto}</span></div></div>`;
const vacio = (dibujo, titulo, texto, accion = "") =>
  `<div class="t vacio">${icono(dibujo)}<h2>${titulo}</h2><p>${texto}</p>${accion}</div>`;
const tabla = (titulos, filas) =>
  `<div class="t tabla"><table><thead><tr>${titulos}</tr></thead><tbody>${filas}</tbody></table></div>`;
const nombre = (juego) => `<span class="juego">${tapa(juego)}${limpio(juego.nombre)}</span>`;

function aro(juego) {
  const hecho = juego.estado === "si";
  const valor = juego.tamano ? (100 * ahorro(juego)) / juego.tamano : 0;
  const texto = hecho ? "ahorrado" : "estimado";
  const arco = valor
    ? `<circle cx="60" cy="60" r="50" stroke="var(--marca)" pathLength="100" stroke-dasharray="${valor} 100" transform="rotate(-90 60 60)"/>`
    : "";
  return `<svg class="aro" viewBox="0 0 120 120" role="img" aria-label="${porcentaje(valor, 100)} ${texto}"><circle cx="60" cy="60" r="50" stroke="var(--pista)"/>${arco}<text x="60" y="64">${porcentaje(valor, 100)}</text><text class="c" x="60" y="81">${texto}</text></svg>`;
}

function analisis() {
  const a = estado.analisis;
  if (!a.activo) return "";
  return `<div class="t analisis"><p><b>Analizando tus juegos</b><span class="s">${limpio(a.nombre)} · ${a.hechos} de ${a.total}</span></p><div class="pista"><div style="width:${(100 * a.hechos) / a.total}%"></div></div></div>`;
}

const espacio = () =>
  estado.discos.map((d) =>
    `<div class="disco"><p><b>${limpio(d.disco)}</b><span class="s">${tamano(d.libre)} libres de ${tamano(d.total)}</span></p><div class="pista"><div style="width:${100 * (1 - d.libre / d.total)}%"></div></div></div>`,
  ).join("");

function enCurso() {
  const tarea = progreso.cola[0];
  const juego = buscar(tarea.id);
  return `<div class="curso">${tapa(juego, "g")}<div><h2>${limpio(juego.nombre)}</h2><p class="s" id="detalle-curso"></p></div><div class="grande" id="numero-curso"></div></div><div class="pista"><div id="barra-curso"></div></div><div class="fila">${boton("pausar", progreso.pausa ? "Seguir" : "Pausar", "", tarea.cancelada)}${boton(`cancelar:${tarea.id}`, "Cancelar", "mal", tarea.cancelada)}</div>`;
}

function falta(tarea) {
  // En pausa no se cuenta el tiempo: al seguir, se mide de nuevo.
  if (progreso.pausa || tarea.cancelada || !tarea.cantidad) {
    medida = null;
    return "";
  }
  const ahora = performance.now();
  const clave = `${tarea.tipo}:${tarea.id}`;
  if (medida?.clave !== clave || tarea.hecho < medida.hecho) {
    medida = { clave, hecho: tarea.hecho, desde: ahora };
  }
  const segundos = (ahora - medida.desde) / 1000;
  const hecho = tarea.hecho - medida.hecho;
  // Con muy poco hecho, el cálculo saltaría de un número a otro.
  if (segundos < 10 || hecho < tarea.total / 50 || tarea.hecho >= tarea.total) return "";
  return ` · faltan ~${duracion(((tarea.total - tarea.hecho) * segundos) / hecho)}`;
}

function pintarProgreso() {
  const tarea = progreso.cola[0];
  if (!tarea) {
    document.title = "Liviano";
    return;
  }
  const avance = tarea.total ? (100 * tarea.hecho) / tarea.total : 0;
  const accion = tarea.tipo === "comprimir" ? "Comprimiendo" : "Descomprimiendo";
  const resto = falta(tarea);
  // Con la ventana minimizada, el avance se ve en la barra de tareas.
  document.title = `${Math.floor(avance)}% · ${progreso.pausa ? "En pausa" : accion} ${buscar(tarea.id).nombre}`;
  if (!$("barra-curso")) return;
  const cuenta = tarea.cantidad
    ? `${numero(tarea.terminados, 0)} de ${numero(tarea.cantidad, 0)} archivos`
    : "revisando archivos";
  const texto = tarea.cancelada
    ? "Cancelando: falta terminar los archivos que ya empezaron"
    : `${progreso.pausa ? "En pausa" : accion} · ${cuenta}${resto}`;
  $("barra-curso").style.width = `${avance}%`;
  $("numero-curso").textContent = `${Math.floor(avance)}%`;
  $("detalle-curso").textContent = texto;
}

const PANTALLAS = {
  inicio() {
    const lista = recomendados();
    const primeros = new Intl.ListFormat("es").format(lista.slice(0, 3).map((j) => j.nombre));
    const aviso = lista.length
      ? `<div class="t destacado"><div><h2>Podés recuperar unos ${tamano(suma(lista, "potencial"))}</h2><p>${limpio(primeros)} ${lista.length > 1 ? "son los que más ayudan" : "es el que falta"}.</p></div>${boton("recomendados", `${icono("apretar")}Comprimir ${lista.length} ${lista.length > 1 ? "recomendados" : "recomendado"}`, "p")}</div>`
      : "";
    const curso = progreso.cola.length
      ? enCurso()
      : '<p class="s">No hay nada en proceso. Elegí un juego de la biblioteca para empezar.</p>';
    return `${cabecera("Inicio", "Cuánto espacio recuperaste y qué conviene hacer ahora")}${analisis()}${aviso}<div class="nums">${dato("apretar", tamano(suma(estado.juegos, "ahorrado")), "recuperados")}${dato("juego", `${comprimidos().length} de ${estado.juegos.length}`, "juegos comprimidos")}${dato("actualizar", cambiados().length, "para volver a comprimir")}</div><div class="cols"><div class="t"><div class="tit"><h2>En curso</h2>${boton("ir:cola", "Ver cola")}</div>${curso}</div><div class="t"><div class="tit"><h2>Discos</h2>${boton("ir:discos", "Ver discos")}</div>${espacio()}</div></div>`;
  },

  biblioteca() {
    if (!estado.juegos.length) {
      return cabecera("Biblioteca", "Tus juegos de Steam") +
        vacio("juego", "No encontramos juegos", "Por ahora Liviano solo busca juegos instalados con Steam.", boton("analizar", "Buscar de nuevo", "p"));
    }
    const opciones = (lista, valor) =>
      lista.map(([v, t]) => `<option value="${v}" ${v === valor ? "selected" : ""}>${t}</option>`).join("");
    const discos = [...new Set(estado.juegos.map((j) => j.disco))].sort();
    // Si se desconectó el disco elegido, el filtro escondería todos los juegos.
    if (!discos.includes(filtro.disco)) filtro.disco = "";
    const situaciones = ["Conviene", "No conviene", "En la cola", "En parte", "Comprimido", "No compatible"];
    const cantidad = marcadosValidos().length;
    return `${cabecera("Biblioteca", "Tus juegos, ordenados por lo que más conviene comprimir", boton("analizar", "Volver a analizar", "", estado.analisis.activo) + boton("marcados", `Comprimir elegidos${cantidad ? ` (${cantidad})` : ""}`, "", !cantidad) + boton("recomendados", "Comprimir recomendados", "p", !recomendados().length))}${analisis()}<div class="nums">${dato("juego", estado.juegos.length, "juegos encontrados")}${dato("disco", tamano(suma(estado.juegos, "tamano") - suma(estado.juegos, "ahorrado")), "ocupan ahora")}${dato("apretar", tamano(suma(recomendados(), "potencial")), "para recuperar (estimado)")}</div><div class="fila filtros"><input type="search" data-filtro="texto" placeholder="Buscar un juego" aria-label="Buscar un juego" value="${limpio(filtro.texto)}"><select data-filtro="disco" aria-label="Disco">${opciones([["", "Todos los discos"], ...discos.map((d) => [d, d])], filtro.disco)}</select><select data-filtro="estado" aria-label="Estado">${opciones([["", "Todos los estados"], ...situaciones.map((s) => [s, s])], filtro.estado)}</select><select data-filtro="orden" aria-label="Orden">${opciones([["ahorro", "Mayor ahorro"], ["tamano", "Más pesados"], ["nombre", "Nombre"]], filtro.orden)}</select></div><div class="bib"><div class="t tabla"><table><thead><tr><th><span class="op">Elegir</span></th><th>Juego</th><th class="op">Disco</th><th class="num">Tamaño</th><th class="num">Ahorro</th><th class="op">Estado</th><th></th></tr></thead><tbody id="filas"></tbody></table></div><aside class="t" id="detalle"></aside></div>`;
  },

  actualizaciones() {
    const lista = cambiados();
    const filas = lista.map((j) =>
      `<tr><td>${nombre(j)}</td><td class="num">${tamano(j.nuevo)}</td><td class="num">${boton(`comprimir:${j.id}`, "Volver a comprimir", "", enCola(j))}</td></tr>`,
    ).join("");
    return cabecera("Actualizaciones", "Juegos que cambiaron después de comprimirlos", boton("analizar", "Buscar cambios", "", estado.analisis.activo) + boton("cambiados", "Volver a comprimir todos", "p", !porRecomprimir().length)) + analisis() +
      (lista.length
        ? `${tabla('<th>Juego</th><th class="num">Sin comprimir</th><th></th>', filas)}<p class="s pie">Solo se procesan los archivos que cambiaron.</p>`
        : vacio("actualizar", "Todo al día", "Cuando un juego se actualiza, los archivos nuevos vuelven a ocupar lo normal. Los vas a ver acá para comprimirlos de nuevo."));
  },

  cola() {
    const resto = progreso.cola.slice(1);
    const filas = resto.map((t) => {
      const juego = buscar(t.id);
      return `<tr><td>${nombre(juego)}</td><td>${t.tipo === "comprimir" ? "Comprimir" : "Descomprimir"}</td><td class="num">${tamano(juego.tamano)}</td><td class="num">${boton(`cancelar:${t.id}`, "Quitar")}</td></tr>`;
    }).join("");
    return cabecera("Cola", "Lo que se está haciendo y lo que sigue", boton("vaciar", "Vaciar la cola", "", !resto.length)) +
      (progreso.cola.length
        ? `<div class="t">${enCurso()}</div>${resto.length ? tabla('<th>Sigue</th><th>Tarea</th><th class="num">Tamaño</th><th></th>', filas) : '<p class="s pie">No hay más juegos esperando.</p>'}`
        : vacio("cola", "La cola está vacía", "Agregá juegos desde la biblioteca. Se hacen de a uno y podés pausar cuando quieras.", boton("ir:biblioteca", "Ir a la biblioteca", "p")));
  },

  discos() {
    const carpetas = estado.bibliotecas.map((ruta) => {
      const juegos = estado.juegos.filter((j) => j.biblioteca === ruta);
      const detalle = juegos.length
        ? `${juegos.length} ${juegos.length > 1 ? "juegos" : "juego"}, ${tamano(suma(juegos, "tamano") - suma(juegos, "ahorrado"))}`
        : "Sin juegos";
      return `<div class="disco"><p><b>${limpio(ruta)}</b></p><span class="s">${detalle}</span></div>`;
    }).join("");
    return `${cabecera("Discos", "Espacio libre y carpetas de juegos")}<div class="cols"><div class="t"><h2>Espacio</h2>${espacio()}</div><div class="t"><h2>Carpetas</h2>${carpetas || '<p class="s">No encontramos Steam en esta PC.</p>'}</div></div>`;
  },

  descomprimir() {
    const lista = comprimidos().sort((a, b) => b.ahorrado - a.ahorrado);
    const filas = lista.map((j) =>
      `<tr><td>${nombre(j)}</td><td class="num op">${tamano(j.tamano)}</td><td class="num">${tamano(j.tamano - j.ahorrado)}</td><td class="num ok">${tamano(j.ahorrado)}</td><td class="num">${boton(`descomprimir:${j.id}`, "Descomprimir", "", enCola(j))}</td></tr>`,
    ).join("");
    return cabecera("Descomprimir", "Volvé un juego a su tamaño original cuando quieras") +
      (lista.length
        ? tabla('<th>Juego</th><th class="num op">Original</th><th class="num">Ahora</th><th class="num">Ahorro</th><th></th>', filas)
        : vacio("volver", "No hay juegos comprimidos", "Los juegos que comprimas van a aparecer acá, para volver atrás con un botón.", boton("ir:biblioteca", "Ir a la biblioteca", "p")));
  },

  actividad() {
    const filas = estado.actividad.map((a) =>
      `<tr><td class="s">${fecha(a.cuando)}</td><td><b class="${a.error ? "error" : ""}">${limpio(a.evento)}</b></td><td>${limpio(a.detalle)}</td></tr>`,
    ).join("");
    return cabecera("Actividad", "Todo lo que hizo el programa", boton("borrar", "Borrar actividad", "", !filas)) +
      (filas
        ? tabla("<th>Cuándo</th><th>Qué pasó</th><th>Detalle</th>", filas)
        : vacio("reloj", "Sin actividad", "Acá se anota cada análisis, compresión y error."));
  },

  ayuda: () =>
    `${cabecera("Cómo funciona", "Lo básico en un minuto")}<div class="t texto"><h2>¿Qué hace?</h2><p>Usa la compresión que ya trae Windows. Los archivos quedan en la misma carpeta y con el mismo nombre, pero ocupan menos.</p><h2>¿Tengo que descomprimir para jugar?</h2><p>No. Windows descomprime en la memoria solo la parte que el juego pide.</p><h2>¿Por qué algunos juegos no convienen?</h2><p>Porque sus archivos ya vienen comprimidos. Si el ahorro estimado es menor al 10%, no los recomendamos.</p><h2>¿Qué pasa si cierro la ventana?</h2><p>Si hay juegos en la cola, Liviano sigue hasta terminarlos. Si volvés a abrirlo, vas a ver el avance. Si está en pausa, se cierra y la cola se vacía: el juego que quedó por la mitad funciona igual y lo podés terminar después.</p><h2>¿Y si el juego se actualiza?</h2><p>Los archivos nuevos vuelven a ocupar lo normal. Los encontrás en Actualizaciones para comprimirlos de nuevo.</p><h2>¿Se puede volver atrás?</h2><p>Sí, en Descomprimir. Necesitás tener libre el espacio que habías recuperado y un poco más, porque Windows copia cada archivo antes de reemplazarlo.</p></div>`,

  ajustes() {
    const temas = [["oscuro", "Oscuro"], ["claro", "Claro"], ["negro", "Negro puro"]];
    return `${cabecera("Ajustes", "Apariencia del programa")}<div class="t"><h2>Tema</h2><p class="s">El borde de la ventana cambia la próxima vez que abras Liviano.</p><div class="fila">${temas.map(([valor, texto]) => `<button class="b ${estado.tema === valor ? "p" : ""}" data-accion="tema:${valor}" aria-pressed="${estado.tema === valor}">${texto}</button>`).join("")}</div></div>`;
  },
};

function pintarFilas() {
  const cuerpo = $("filas");
  if (!cuerpo) return;
  const ordenes = {
    ahorro: (a, b) => ahorro(b) - ahorro(a),
    tamano: (a, b) => b.tamano - a.tamano,
    nombre: (a, b) => a.nombre.localeCompare(b.nombre),
  };
  const texto = simple(filtro.texto);
  const lista = estado.juegos
    .filter((j) => simple(j.nombre).includes(texto))
    .filter((j) => !filtro.disco || j.disco === filtro.disco)
    .filter((j) => !filtro.estado || situacion(j) === filtro.estado)
    .sort(ordenes[filtro.orden]);
  if (!buscar(elegido)) elegido = lista.length ? lista[0].id : null;
  cuerpo.innerHTML = lista.map((j) => {
    const hecho = j.estado === "si";
    const libre = sePuedeComprimir(j);
    const clase = hecho ? "ok" : j.conviene ? "" : "s";
    const cifra = j.estado === "sin" ? "…" : `${hecho ? "" : "~"}${tamano(ahorro(j))}`;
    const final = hecho
      ? `<span class="ok">${icono("listo")}</span>`
      : `<button class="red" data-accion="comprimir:${j.id}" aria-label="Comprimir ${limpio(j.nombre)}" title="Comprimir" ${libre ? "" : "disabled"}>${icono("apretar")}</button>`;
    return `<tr class="${j.id === elegido ? "sel" : ""}"><td><input type="checkbox" data-marca="${j.id}" aria-label="Elegir ${limpio(j.nombre)}" ${marcados.has(j.id) && libre ? "checked" : ""} ${libre ? "" : "disabled"}></td><td><button class="juego" data-accion="ver:${j.id}">${tapa(j)}${limpio(j.nombre)}</button></td><td class="op">${limpio(j.disco)}</td><td class="num">${j.tamano ? tamano(j.tamano) : "…"}</td><td class="num"><span class="${hecho ? "ok" : ""}">${cifra}</span><br><span class="s">${j.estado === "sin" ? "" : porcentaje(ahorro(j), j.tamano)}</span></td><td class="op ${clase}">${situacion(j)}</td><td class="num">${final}</td></tr>`;
  }).join("") || '<tr><td colspan="7"><p class="s nada">Ningún juego coincide con la búsqueda.</p></td></tr>';
  pintarDetalle();
}

function pintarDetalle() {
  const juego = buscar(elegido);
  const panel = $("detalle");
  if (!juego) {
    panel.innerHTML = '<p class="s">Elegí un juego para ver el detalle.</p>';
    return;
  }
  if (juego.estado === "sin") {
    panel.innerHTML = `<div class="nombre">${tapa(juego)}<h2>${limpio(juego.nombre)}</h2></div><p class="s">Todavía no lo analizamos.</p>`;
    return;
  }
  const hecho = juego.estado === "si";
  const botones = [];
  if (!hecho) {
    botones.push(boton(`comprimir:${juego.id}`, `${icono("apretar")}${juego.estado === "parte" ? "Seguir comprimiendo" : "Comprimir"}`, juego.conviene ? "p" : "", !sePuedeComprimir(juego)));
  }
  if (juego.ahorrado) botones.push(boton(`descomprimir:${juego.id}`, "Descomprimir", "", enCola(juego)));
  const nota = !juego.apto
    ? '<p class="s pie">El disco no usa NTFS, el formato que necesita la compresión de Windows.</p>'
    : juego.estado === "no" && !juego.conviene
      ? '<p class="s pie">Ganarías muy poco: sus archivos ya vienen comprimidos.</p>'
      : "";
  panel.innerHTML = `<div class="nombre">${tapa(juego)}<h2>${limpio(juego.nombre)}</h2></div>${aro(juego)}<dl><dt>Original</dt><dd>${tamano(juego.tamano)}</dd><dt>Ahora</dt><dd>${tamano(juego.tamano - juego.ahorrado)}</dd>${hecho || !juego.apto ? "" : `<dt>Quedaría en</dt><dd>~${tamano(juego.tamano - ahorro(juego))}</dd><dt>Tardaría</dt><dd>~${duracion(juego.pendiente / estado.velocidad)}</dd>`}<dt>Archivos</dt><dd>${numero(juego.archivos, 0)}</dd><dt>Estado</dt><dd>${situacion(juego)}</dd></dl><div class="fila">${botones.join("")}</div>${nota}`;
}

// Redibujar en medio de un clic o con una lista abierta haría perder lo que se estaba eligiendo.
const usando = () =>
  apretado || (CSS.supports("selector(select:open)") && document.querySelector("select:open"));

function pintar() {
  pendiente = false;
  document.documentElement.dataset.tema = estado.tema;
  const cuentas = { cola: progreso.cola.length, actualizaciones: cambiados().length };
  const activo = document.activeElement?.dataset;
  const foco = activo?.accion ? `[data-accion="${activo.accion}"]` : activo?.filtro ? `[data-filtro="${activo.filtro}"]` : activo?.marca ? `[data-marca="${activo.marca}"]` : null;
  const cursor = document.activeElement?.selectionStart;
  menu.innerHTML = SECCIONES.map((s) => {
    if (!s) return "<hr>";
    const cuenta = cuentas[s[0]];
    return `<button data-accion="ir:${s[0]}" title="${s[2]}" aria-label="${s[2]}${cuenta ? `, ${cuenta}` : ""}" ${vista === s[0] ? 'aria-current="page"' : ""}>${icono(s[1])}<span>${s[2]}</span>${cuenta ? `<i>${cuenta}</i>` : ""}</button>`;
  }).join("");
  const lugar = main.scrollTop;
  main.innerHTML = PANTALLAS[vista]();
  main.scrollTop = lugar;
  pintarFilas();
  pintarProgreso();
  if (foco) {
    const destino = document.querySelector(foco);
    destino?.focus({ preventScroll: true });
    if (activo.filtro === "texto") destino?.setSelectionRange(cursor, cursor);
  }
}

function avisar(texto, fijo = false) {
  const aviso = $("aviso");
  aviso.textContent = texto;
  aviso.classList.add("ve");
  clearTimeout(reloj);
  if (!fijo) reloj = setTimeout(() => aviso.classList.remove("ve"), 3500);
}

function preguntar(titulo, texto, aceptar) {
  const dialogo = $("pregunta");
  $("pregunta-titulo").textContent = titulo;
  $("pregunta-texto").textContent = texto;
  $("pregunta-si").textContent = aceptar;
  dialogo.returnValue = "no";
  return new Promise((listo) => {
    dialogo.onclose = () => listo(dialogo.returnValue === "si");
    dialogo.showModal();
  });
}

async function leer(ruta, opciones) {
  const respuesta = await fetch(ruta, opciones);
  if (!respuesta.ok) throw new Error(respuesta.status);
  return respuesta.json();
}

const mandar = (accion, datos = {}) =>
  leer("/api/accion", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ accion, ...datos }),
  });

async function actualizar() {
  const primera = !estado;
  const anterior = estado?.actividad[0]?.id ?? 0;
  estado = await leer("/api/estado");
  progreso = estado;
  const ultimo = estado.actividad[0];
  if (!primera && ultimo && ultimo.id > anterior && !ultimo.evento.startsWith("Análisis")) {
    avisar(`${ultimo.evento}. ${ultimo.detalle}`);
  }
  if (usando()) pendiente = true;
  else pintar();
}

async function seguir() {
  try {
    if (!estado) {
      await actualizar();
    } else {
      const nuevo = await leer("/api/progreso");
      if (nuevo.version !== progreso.version) await actualizar();
      else {
        progreso = nuevo;
        if (pendiente && !usando()) pintar();
        else pintarProgreso();
      }
    }
    if (!conectado) $("aviso").classList.remove("ve");
    conectado = true;
  } catch {
    conectado = false;
    document.title = "Liviano";
    // Queda a la vista: si no, la ventana parece andar con el último avance congelado.
    if (!$("aviso").classList.contains("ve")) {
      avisar("Liviano se cerró. Volvé a abrirlo para seguir.", true);
    }
  }
  setTimeout(seguir, 600);
}

async function comprimir(ids) {
  const { cantidad } = await mandar("comprimir", { ids });
  if (cantidad) avisar(cantidad > 1 ? `${cantidad} juegos en la cola` : `${buscar(ids[0]).nombre}: en la cola`);
}

const ACCIONES = {
  ir(destino) {
    vista = destino;
    pintar();
    main.scrollTop = 0;
  },
  ver(id) {
    elegido = id;
    pintarFilas();
  },
  async comprimir(id) {
    const juego = buscar(id);
    if (juego.estado === "no" && !juego.conviene) {
      const texto = `En ${juego.nombre} recuperarías cerca de ${tamano(juego.potencial)} (${porcentaje(juego.potencial, juego.tamano)}). Podés hacerlo igual, pero vas a ganar poco.`;
      if (!(await preguntar("No conviene comprimirlo", texto, "Comprimir igual"))) return;
    }
    await comprimir([id]);
  },
  async descomprimir(id) {
    const juego = buscar(id);
    const disco = estado.discos.find((d) => d.disco === juego.disco);
    // El motor pide el mismo GB de margen, además de la copia del archivo más grande.
    const necesario = juego.ahorrado + GB;
    if (disco && disco.libre < necesario) {
      const texto = `Hacen falta unos ${tamano(necesario)} libres en ${disco.disco} y hay ${tamano(disco.libre)}. Si no alcanza, el juego queda como está.`;
      if (!(await preguntar("Falta espacio para descomprimir", texto, "Intentar igual"))) return;
    } else {
      const texto = `Va a volver a ocupar ${tamano(juego.ahorrado)} más. El juego no se borra.`;
      if (!(await preguntar(`¿Descomprimir ${juego.nombre}?`, texto, "Descomprimir"))) return;
    }
    await mandar("descomprimir", { ids: [id] });
  },
  async recomendados() {
    const lista = recomendados();
    const titulo = `¿Comprimir ${lista.length} ${lista.length > 1 ? "juegos" : "juego"}?`;
    const texto = `Vas a recuperar unos ${tamano(suma(lista, "potencial"))} en ~${duracion(suma(lista, "pendiente") / estado.velocidad)}. Cerrá esos juegos antes de empezar. Podés volver atrás cuando quieras.`;
    if (!(await preguntar(titulo, texto, "Comprimir"))) return;
    await comprimir(lista.map((j) => j.id));
    vista = "cola";
  },
  async marcados() {
    const ids = marcadosValidos();
    marcados = new Set();
    await comprimir(ids);
  },
  cambiados: () => comprimir(porRecomprimir().map((j) => j.id)),
  pausar: () => mandar("pausar"),
  cancelar: (id) => mandar("cancelar", { ids: [id] }),
  vaciar: () => mandar("vaciar"),
  analizar: () => mandar("analizar"),
  async borrar() {
    if (await preguntar("¿Borrar la actividad?", "Se borra la lista, no los juegos ni su compresión.", "Borrar")) {
      await mandar("borrar");
    }
  },
  tema: (valor) => mandar("tema", { valor }),
};

document.addEventListener("click", async (evento) => {
  const origen = evento.target.closest("[data-accion]");
  if (!origen || !estado) return;
  const [accion, valor] = origen.dataset.accion.split(":");
  try {
    await ACCIONES[accion](valor);
    if (!["ir", "ver"].includes(accion)) await actualizar();
  } catch {
    avisar("No se pudo completar. Fijate si Liviano sigue abierto.");
  }
});

for (const tipo of ["pointerdown", "pointermove", "pointerup", "pointercancel"]) {
  document.addEventListener(tipo, (evento) => {
    // En una lista, el navegador puede no avisar cuándo se suelta el botón: para eso está :open.
    apretado = evento.buttons > 0 && !evento.target.matches?.("select");
  });
}

document.addEventListener("input", (evento) => {
  const { marca, filtro: campo } = evento.target.dataset;
  if (marca) {
    marcados[evento.target.checked ? "add" : "delete"](marca);
    pintar();
  } else if (campo) {
    filtro[campo] = evento.target.value;
    pintarFilas();
  }
});

document.addEventListener("error", (evento) => {
  if (!evento.target.matches?.(".tapa img")) return;
  sinTapa.add(evento.target.getAttribute("src").split("/").pop());
  evento.target.remove();
}, true);

addEventListener("pagehide", () => {
  navigator.sendBeacon("/api/accion", JSON.stringify({ accion: "cerrar" }));
});

seguir();
