"use strict";

/* ---------- small helpers ---------- */

const app = document.getElementById("app");

const ICONS = {
  up: "M5 14l7-7 7 7",
  down: "M5 10l7 7 7-7",
  before: "M10 5l7 7-7 7",
  after: "M14 5l-7 7 7 7",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  more: "M4 20l4-1L19 8l-3-3L5 16z",
};

function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "value" || key === "checked" || key === "disabled" || key === "hidden") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return el;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
  shape.setAttribute("d", ICONS[name]);
  svg.append(shape);
  return svg;
}

const iconButton = (name, label, onclick, disabled) =>
  h("button", { type: "button", class: "icon", title: label, "aria-label": label, onclick, disabled }, icon(name));

const fa = (number) => number.toLocaleString("fa-IR", { useGrouping: false });
const fileUrl = (path) => "/" + path.split("/").map(encodeURIComponent).join("/");
const plain = (text) => text.replace(/\[([^\]\n]+)\]\([^\s)]+\)/g, "$1").replace(/\*/g, "");
const when = (iso) => new Date(iso).toLocaleString("fa-IR", { dateStyle: "long", timeStyle: "short" });

function photo(path, className, alt = "") {
  return path ? h("img", { class: className, src: fileUrl(path), alt, loading: "lazy" }) : h("div", { class: className });
}

function toast(message, { bad = false, action, onaction } = {}) {
  const box = h("div", { class: bad ? "toast bad" : "toast" }, h("span", null, message));
  if (action) {
    box.append(
      h("button", { type: "button", class: "link", onclick: () => { box.remove(); onaction(); } }, action)
    );
  }
  document.getElementById("toasts").append(box);
  setTimeout(() => box.remove(), action || bad ? 9000 : 4000);
}

class ApiError extends Error {
  constructor(status, body) {
    super(body.error || "ارتباط با سرور برقرار نشد. اینترنت را بررسی کنید و دوباره امتحان کنید.");
    this.status = status;
    this.body = body;
  }
}

async function api(name, body, raw) {
  let response;
  try {
    response = await fetch("api/" + name, body === undefined
      ? { cache: "no-store" }
      : {
          method: "POST",
          headers: { "X-Yasi-Admin": "1", "Content-Type": raw ? "application/octet-stream" : "application/json" },
          body: raw ? body : JSON.stringify(body),
        });
  } catch {
    throw new ApiError(0, {});
  }
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new ApiError(response.status, answer);
    if (response.status === 401 && name !== "state") askToSignInAgain();
    throw error;
  }
  return answer;
}

/* ---------- state and saving ---------- */

let content = null;
let revision = 0;
let publishedAt = null;
let hasDraft = false;
let edits = 0; // counts local changes
let savedEdits = 0; // the last change the server has
let saveError = "";
let conflict = false;
let saveTimer = null;
let saving = null;
let view = { name: "series" };

function adopt(state) {
  content = state.content;
  takeStatus(state);
  savedEdits = edits;
}

function takeStatus(state) {
  revision = state.revision;
  hasDraft = state.hasDraft;
  publishedAt = state.publishedAt;
  saveError = "";
  drawStatus();
}

function changed() {
  edits++;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(save, 1000);
  drawStatus();
}

async function save() {
  clearTimeout(saveTimer);
  if (saving) await saving;
  if (savedEdits === edits) return true;
  if (conflict) return false;
  const sending = edits;
  // New pages get their file name from the server; these are the objects to copy the names into.
  const sent = {
    seriesItems: content.series.slice(),
    seriesPages: content.series.map((item) => item.textPage),
    newsPages: content.news.map((item) => item.textPage),
  };
  saving = (async () => {
    try {
      const state = await api("draft", { content, revision });
      sent.seriesItems.forEach((item, i) => { item.file = item.file || state.content.series[i].file; });
      for (const [pages, items] of [[sent.seriesPages, state.content.series], [sent.newsPages, state.content.news]]) {
        pages.forEach((page, i) => { if (page && items[i].textPage) page.file = page.file || items[i].textPage.file; });
      }
      savedEdits = sending;
      takeStatus(state);
      return true;
    } catch (error) {
      saveError = error.message;
      conflict = error.body.code === "conflict";
      drawStatus();
      if (error.status === 0 || error.status >= 500) saveTimer = setTimeout(save, 10000);
      return false;
    }
  })();
  const ok = await saving;
  saving = null;
  return ok && savedEdits === edits ? true : ok ? save() : false;
}

window.addEventListener("beforeunload", (event) => {
  if (content && savedEdits !== edits) event.preventDefault();
});

function drawStatus() {
  const status = document.getElementById("status");
  if (!status) return;
  const pending = hasDraft || savedEdits !== edits;
  let message = publishedAt ? "همهٔ تغییرها روی سایت است" : "سایت بدون تغییر است";
  if (saveError) message = "ذخیره نشد: " + saveError;
  else if (savedEdits !== edits) message = "در حال ذخیرهٔ پیش‌نویس…";
  else if (pending) message = "پیش‌نویس ذخیره شد؛ هنوز روی سایت نیست";
  status.className = "status" + (saveError ? " failed" : pending ? " pending" : "");
  status.textContent = message;
  document.getElementById("publish").disabled = !pending;
  document.getElementById("discard").hidden = !pending;
}

/* ---------- moving, removing, uploading ---------- */

function move(list, from, to) {
  if (to < 0 || to >= list.length || from === to) return;
  list.splice(to, 0, ...list.splice(from, 1));
  changed();
  draw();
}

function removeFrom(list, index, message) {
  const [item] = list.splice(index, 1);
  changed();
  draw();
  toast(message, {
    action: "برگرداندن",
    onaction: () => {
      list.splice(Math.min(index, list.length), 0, item);
      changed();
      draw();
    },
  });
}

function moveButtons(list, index) {
  return [
    iconButton("up", "بالاتر", () => move(list, index, index - 1), index === 0),
    iconButton("down", "پایین‌تر", () => move(list, index, index + 1), index === list.length - 1),
  ];
}

const send = (file, kind) =>
  api(`upload?kind=${kind}&name=${encodeURIComponent(file.name)}`, file, true);

function fileButton(label, { accept = "image/jpeg,image/png,image/webp", multiple = false, main = false }, onfiles) {
  const input = h("input", {
    type: "file",
    accept,
    multiple,
    hidden: true,
    onchange: () => {
      const files = [...input.files];
      input.value = "";
      if (files.length) onfiles(files);
    },
  });
  return h("span", null, input,
    h("button", { type: "button", class: main ? "btn main" : "btn", onclick: () => input.click() }, label));
}

async function uploadOne(file, kind) {
  toast("در حال فرستادن فایل…");
  try {
    return await send(file, kind);
  } catch (error) {
    toast(error.message, { bad: true });
    return null;
  }
}

/* ---------- fields ---------- */

function field(label, target, key, { rows, size = "", hint, dir = "auto", placeholder } = {}) {
  const input = h(rows ? "textarea" : "input", {
    rows,
    dir,
    placeholder,
    value: target[key] || "",
    oninput: () => {
      target[key] = input.value;
      changed();
    },
  });
  return h("label", { class: "field " + size }, h("span", null, label), input, hint && h("small", null, hint));
}

function check(label, value, onchange) {
  const input = h("input", { type: "checkbox", checked: value, onchange: () => onchange(input.checked) });
  return h("label", { class: "check" }, input, label);
}

// A single photo with "upload another" and, when there are works, "choose from the works".
function picture(label, target, key, { kind, thumbKey, works, workKey = "image", optional, hint }) {
  const actions = h("div", { class: "actions" });
  actions.append(
    fileButton(target[key] ? "عوض کردن عکس" : "آپلود عکس", {}, async ([file]) => {
      const saved = await uploadOne(file, kind);
      if (!saved) return;
      target[key] = saved.image;
      if (thumbKey) target[thumbKey] = saved.thumb;
      changed();
      draw();
    })
  );
  if (works && works.length) {
    actions.append(h("button", {
      type: "button",
      class: "link",
      onclick: () => choose(works, (work) => {
        target[key] = work[workKey];
        changed();
        draw();
      }),
    }, "انتخاب از آثار مجموعه"));
  }
  if (optional && target[key]) {
    actions.append(h("button", {
      type: "button",
      class: "link",
      onclick: () => {
        target[key] = "";
        if (thumbKey) target[thumbKey] = "";
        changed();
        draw();
      },
    }, "برداشتن عکس"));
  }
  return h("div", { class: "field half picture" },
    h("span", { class: "label" }, label),
    target[key] ? photo(target[key], "frame-img", label) : h("div", { class: "empty" }, "بدون عکس"),
    actions,
    hint && h("small", null, hint));
}

const MARKUP_HINT =
  "بین دو پاراگراف یک خط خالی بگذارید. برای کج شدن، متن را بین دو ستاره بنویسید: \u2066*text*\u2069 و برای لینک: \u2066[text](https://…)\u2069";

function textPageFields(owner, title, works) {
  const box = h("section", { class: "section" }, h("h2", null, "صفحهٔ متن کامل (Read More)"));
  box.append(check("این بخش یک صفحهٔ متن جدا داشته باشد", Boolean(owner.textPage), (on) => {
    if (on) {
      owner.textPage = owner.removedTextPage || { file: "", heading: plain(title), description: "", body: "", image: "", imageFirst: false };
    } else {
      Object.defineProperty(owner, "removedTextPage", { value: owner.textPage, configurable: true, enumerable: false });
      owner.textPage = null;
    }
    changed();
    draw();
  }));
  const page = owner.textPage;
  if (page) {
    box.append(h("div", { class: "fields" },
      field("عنوان صفحه", page, "heading"),
      field("متن", page, "body", { rows: 10, hint: MARKUP_HINT }),
      picture("عکس صفحه", page, "image", { kind: "page", works, optional: true })));
  }
  return box;
}

/* ---------- dialogs ---------- */

function dialog(className, ...children) {
  const box = h("dialog", { class: className }, ...children);
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal();
  return box;
}

function ask({ title, text, fields = [], yes, danger = false }) {
  return new Promise((resolve) => {
    let answer = null;
    const inputs = fields.map((item) =>
      h("input", { type: item.type || "text", dir: "auto", required: !item.optional, autocomplete: item.autocomplete || "off", minlength: item.minlength }));
    const box = dialog("",
      h("form", {
        onsubmit: (event) => {
          event.preventDefault();
          answer = inputs.length ? inputs.map((input) => input.value) : true;
          box.close();
        },
      },
        h("h2", null, title),
        text && h("p", null, text),
        fields.map((item, i) => h("label", { class: "field" }, h("span", null, item.label), inputs[i])),
        h("div", { class: "actions" },
          h("button", { class: danger ? "btn danger" : "btn main" }, yes),
          h("button", { type: "button", class: "btn quiet", onclick: () => box.close() }, "انصراف"))));
    box.addEventListener("close", () => resolve(answer));
  });
}

function choose(works, onpick) {
  const box = dialog("wide",
    h("form", { method: "dialog" },
      h("h2", null, "یک عکس را انتخاب کنید"),
      h("div", { class: "choices" }, works.map((work, i) =>
        h("button", { type: "button", "aria-label": work.caption || "عکس " + fa(i + 1), onclick: () => { box.close(); onpick(work); } },
          photo(work.thumb, "")))),
      h("div", null, h("button", { class: "btn" }, "انصراف"))));
}

/* ---------- views ---------- */

const VIEWS = {
  series: ["مجموعه‌ها و آثار", seriesList],
  news: ["خبرها", newsList],
  about: ["دربارهٔ هنرمند", aboutView],
  home: ["صفحهٔ اول", homeView],
  history: ["نسخه‌های قبلی", historyView],
  settings: ["تنظیمات", settingsView],
};

function go(name, item) {
  view = { name, item };
  draw();
  window.scrollTo(0, 0);
}

function draw() {
  const box = document.getElementById("view");
  if (!box) return;
  document.querySelectorAll(".side nav button").forEach((button) => {
    if (button.dataset.view === view.name) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  const scroll = window.scrollY;
  let body;
  if (view.name === "series" && content.series.includes(view.item)) body = seriesView(view.item);
  else if (view.name === "news" && content.news.includes(view.item)) body = newsView(view.item);
  else body = VIEWS[view.name][1]();
  box.replaceChildren(...[body].flat(Infinity).filter(Boolean));
  window.scrollTo(0, scroll);
}

const back = (name, label) =>
  h("p", { class: "back" }, h("button", { type: "button", class: "link", onclick: () => go(name) }, "→ " + label));

function seriesList() {
  const add = async () => {
    const answer = await ask({
      title: "مجموعهٔ تازه",
      fields: [{ label: "عنوان (همان‌طور که روی سایت می‌آید)" }, { label: "سال", optional: true }],
      yes: "ساختن مجموعه",
    });
    if (!answer) return;
    const item = {
      file: "", category: content.works.categories[0], visible: false, title: answer[0], year: answer[1], cover: "",
      heading: "", pageTitle: "", description: "", intro: "", hero: "", topSpace: true, softCaptions: true, pdf: "",
      textPage: null, works: [],
    };
    content.series.unshift(item);
    changed();
    go("series", item);
  };
  const parts = [h("div", { class: "head" }, h("h1", null, "مجموعه‌ها و آثار"),
    h("button", { type: "button", class: "btn main", onclick: add }, "افزودن مجموعه"))];

  content.works.categories.forEach((category, position) => {
    const members = content.series.filter((item) => item.category === category);
    // Moving a series swaps it with its neighbour in the same category.
    const swap = (item, neighbour) => {
      const a = content.series.indexOf(item);
      const b = content.series.indexOf(neighbour);
      [content.series[a], content.series[b]] = [content.series[b], content.series[a]];
      changed();
      draw();
    };
    parts.push(h("section", { class: "group" },
      h("div", { class: "head" },
        h("h2", null, h("bdi", null, category)),
        h("div", { class: "actions" },
          h("button", { type: "button", class: "link", onclick: () => renameCategory(position) }, "تغییر نام دسته"),
          members.length === 0 && content.works.categories.length > 1 &&
            h("button", { type: "button", class: "link", onclick: () => removeFrom(content.works.categories, position, "دسته حذف شد.") }, "حذف دسته"))),
      members.length === 0 && h("p", { class: "note" }, "این دسته هنوز مجموعه‌ای ندارد و روی سایت دیده نمی‌شود."),
      members.length > 0 && h("div", { class: "rows" }, members.map((item, i) =>
        h("div", { class: item.visible ? "row" : "row off" },
          photo(item.cover || (item.works[0] || {}).thumb, "thumb"),
          h("button", { type: "button", class: "open", onclick: () => go("series", item) },
            h("strong", null, item.title),
            h("span", null, [item.year && h("bdi", null, item.year), item.year && "، ", fa(item.works.length) + " اثر"].filter(Boolean)),
            !item.visible && h("span", { class: "tag-off" }, "، پنهان از سایت")),
          h("div", { class: "tools" },
            iconButton("up", "بالاتر", () => swap(item, members[i - 1]), i === 0),
            iconButton("down", "پایین‌تر", () => swap(item, members[i + 1]), i === members.length - 1)))))));
  });
  parts.push(h("button", {
    type: "button",
    class: "link",
    onclick: async () => {
      const answer = await ask({ title: "دستهٔ تازه", text: "مثل Painting یا Drawing", fields: [{ label: "نام دسته" }], yes: "افزودن" });
      const name = answer && answer[0].trim();
      if (!name || content.works.categories.includes(name)) return;
      content.works.categories.push(name);
      changed();
      draw();
    },
  }, "افزودن دسته"));
  return parts;
}

async function renameCategory(position) {
  const old = content.works.categories[position];
  const answer = await ask({ title: `نام تازهٔ دستهٔ «${old}»`, fields: [{ label: "نام دسته" }], yes: "تغییر نام" });
  const name = answer && answer[0].trim();
  if (!name || name === old) return;
  if (content.works.categories.includes(name)) return toast("دسته‌ای با این نام هست.", { bad: true });
  content.works.categories[position] = name;
  content.series.forEach((item) => { if (item.category === old) item.category = name; });
  changed();
  draw();
}

function visibility(item, name) {
  return !item.visible && h("div", { class: "notice" },
    h("span", null, `این ${name} پنهان است و با انتشار هم روی سایت دیده نمی‌شود.`),
    h("button", {
      type: "button",
      class: "btn",
      onclick: () => {
        if (item.works && !item.works.length) return toast("اول دست‌کم یک عکس به مجموعه اضافه کنید.", { bad: true });
        item.visible = true;
        changed();
        draw();
      },
    }, "نمایش روی سایت"));
}

function seriesView(item) {
  const category = h("select", {
    dir: "auto",
    onchange: () => {
      item.category = category.value;
      changed();
    },
  }, content.works.categories.map((name) => h("option", { value: name }, name)));
  category.value = item.category;

  const pdf = h("div", { class: "field half" }, h("span", { class: "label" }, "متن نمایشگاه (PDF)"),
    h("div", { class: "actions" },
      item.pdf && h("a", { href: fileUrl(item.pdf), target: "_blank", dir: "ltr" }, item.pdf.split("/").pop()),
      fileButton(item.pdf ? "عوض کردن PDF" : "آپلود PDF", { accept: "application/pdf" }, async ([file]) => {
        const saved = await uploadOne(file, "pdf");
        if (!saved) return;
        item.pdf = saved.pdf;
        changed();
        draw();
      }),
      item.pdf && h("button", { type: "button", class: "link", onclick: () => { item.pdf = ""; changed(); draw(); } }, "برداشتن PDF")));

  return [
    back("series", "همهٔ مجموعه‌ها"),
    h("div", { class: "head" }, h("h1", null, h("bdi", null, item.title)),
      h("div", { class: "actions" },
        item.visible && h("button", { type: "button", class: "btn", onclick: () => { item.visible = false; changed(); draw(); } }, "پنهان کردن"),
        h("button", {
          type: "button",
          class: "btn danger",
          onclick: () => {
            const index = content.series.indexOf(item);
            go("series");
            removeFrom(content.series, index, "مجموعه حذف شد. با انتشار، از سایت هم برداشته می‌شود.");
          },
        }, "حذف مجموعه"))),
    visibility(item, "مجموعه"),
    h("div", { class: "fields" },
      field("عنوان", item, "title", { size: "half" }),
      field("سال", item, "year", { size: "third", hint: "اگر خالی باشد، سالی نوشته نمی‌شود." }),
      h("label", { class: "field third" }, h("span", null, "دسته"), category),
      field("معرفی کوتاه", item, "intro", { rows: 3, hint: MARKUP_HINT })),
    worksEditor(item),
    h("section", { class: "section" }, h("h2", null, "عکس‌های معرفی و PDF"),
      h("div", { class: "fields" },
        picture("عکس روی صفحهٔ Works", item, "cover", { kind: "work", works: item.works, workKey: "thumb" }),
        picture("عکس بالای صفحهٔ مجموعه", item, "hero", { kind: "page", works: item.works }),
        pdf)),
    textPageFields(item, item.title, item.works),
    h("details", null, h("summary", null, "تنظیمات بیشتر"),
      h("div", { class: "fields" },
        field("تیتر داخل صفحه", item, "heading", { size: "half", hint: "اگر خالی باشد، همان عنوان مجموعه می‌آید." }),
        field("توضیح برای گوگل", item, "description", { rows: 2, hint: "اگر خالی باشد، از معرفی کوتاه ساخته می‌شود." }))),
  ];
}

function worksEditor(item) {
  const list = item.works;
  const progress = h("span", null, "یا عکس‌ها را بکشید و اینجا رها کنید.");

  const addFiles = async (files) => {
    let done = 0;
    for (const file of files) {
      progress.textContent = `در حال فرستادن عکس ${fa(done + 1)} از ${fa(files.length)}…`;
      try {
        const saved = await send(file, "work");
        const caption = file.name.replace(/\.[^.]+$/, "").replace(/_/g, " ");
        // Camera names such as IMG_2041 are not worth showing as a caption.
        list.push({ ...saved, caption: /^(img|dsc|pxl|image|photo|whatsapp|screenshot)?[\s\d()-]*$/i.test(caption) || /whatsapp|screenshot/i.test(caption) ? "" : caption, alt: "" });
        if (!item.cover) item.cover = saved.thumb;
        if (!item.hero) item.hero = saved.image;
        changed();
      } catch (error) {
        toast(`${file.name}: ${error.message}`, { bad: true });
        if (error.status === 401) break;
      }
      done++;
    }
    draw();
  };

  const drop = h("div", {
    class: "drop",
    ondragover: (event) => {
      if (!event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      drop.classList.add("over");
    },
    ondragleave: () => drop.classList.remove("over"),
    ondrop: (event) => {
      event.preventDefault();
      drop.classList.remove("over");
      const files = [...event.dataTransfer.files];
      if (files.length) addFiles(files);
    },
  }, fileButton("افزودن عکس آثار", { multiple: true, main: true }, addFiles), progress);

  let dragged = null;
  const cards = list.map((work, i) => {
    const caption = h("textarea", {
      rows: 2,
      dir: "auto",
      "aria-label": "شرح اثر " + fa(i + 1),
      placeholder: "Title, technique, size, year",
      value: work.caption,
      oninput: () => {
        work.caption = caption.value;
        changed();
      },
    });
    const image = photo(work.thumb, "photo", work.caption || "اثر " + fa(i + 1));
    image.draggable = true;
    const card = h("article", {
      class: "work",
      ondragstart: (event) => {
        if (event.target !== image) return;
        dragged = i;
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", "");
        card.classList.add("dragging");
      },
      ondragend: () => { dragged = null; card.classList.remove("dragging"); },
      ondragover: (event) => {
        if (dragged === null) return;
        event.preventDefault();
        card.classList.toggle("target", dragged !== i);
      },
      ondragleave: () => card.classList.remove("target"),
      ondrop: (event) => {
        if (dragged === null) return;
        event.preventDefault();
        card.classList.remove("target");
        move(list, dragged, i);
      },
    }, image, caption,
      h("div", { class: "tools" },
        h("span", { class: "count" }, fa(i + 1)),
        iconButton("before", "جلوتر", () => move(list, i, i - 1), i === 0),
        iconButton("after", "عقب‌تر", () => move(list, i, i + 1), i === list.length - 1),
        iconButton("more", "عوض کردن عکس", () => replacePhoto(work)),
        iconButton("trash", "حذف اثر", () => removeFrom(list, i, "اثر حذف شد."))));
    return card;
  });

  return h("section", { class: "section" },
    h("h2", null, `آثار (${fa(list.length)})`),
    drop,
    list.length > 0 && h("p", { class: "note" }, "زیر هر عکس شرح اثر را بنویسید. برای جابه‌جایی، عکس را بکشید یا از فلش‌ها استفاده کنید."),
    h("div", { class: "works" }, cards));
}

function replacePhoto(work) {
  const input = h("input", {
    type: "file",
    accept: "image/jpeg,image/png,image/webp",
    onchange: async () => {
      const saved = input.files[0] && (await uploadOne(input.files[0], "work"));
      if (!saved) return;
      Object.assign(work, saved);
      changed();
      draw();
    },
  });
  input.click();
}

function newsList() {
  const add = async () => {
    const answer = await ask({ title: "خبر تازه", fields: [{ label: "عنوان" }], yes: "ساختن خبر" });
    if (!answer) return;
    const item = {
      visible: true, date: "", year: String(new Date().getFullYear()), tag: "", title: answer[0], venue: "", text: "",
      link: "", linkLabel: "", image: "", thumb: "", textPage: null,
    };
    content.news.unshift(item);
    changed();
    go("news", item);
  };
  return [
    h("div", { class: "head" }, h("h1", null, "خبرها"),
      h("button", { type: "button", class: "btn main", onclick: add }, "افزودن خبر")),
    h("div", { class: "rows" }, content.news.map((item, i) =>
      h("div", { class: item.visible ? "row" : "row off" },
        photo(item.thumb, "thumb"),
        h("button", { type: "button", class: "open", onclick: () => go("news", item) },
          h("strong", null, plain(item.title)),
          h("span", null, h("bdi", null, [item.date.replace("\n", " "), item.year].filter(Boolean).join(" "))),
          !item.visible && h("span", { class: "tag-off" }, "، پنهان از سایت")),
        h("div", { class: "tools" }, moveButtons(content.news, i))))),
  ];
}

function newsView(item) {
  const tags = [...new Set(content.news.map((entry) => entry.tag).filter(Boolean))];
  const tag = field("نوع خبر", item, "tag", { size: "half", hint: "مثل Solo Exhibition یا Art Fair" });
  tag.querySelector("input").setAttribute("list", "tags");
  return [
    back("news", "همهٔ خبرها"),
    h("div", { class: "head" }, h("h1", null, h("bdi", null, plain(item.title))),
      h("div", { class: "actions" },
        item.visible && h("button", { type: "button", class: "btn", onclick: () => { item.visible = false; changed(); draw(); } }, "پنهان کردن"),
        h("button", {
          type: "button",
          class: "btn danger",
          onclick: () => {
            const index = content.news.indexOf(item);
            go("news");
            removeFrom(content.news, index, "خبر حذف شد.");
          },
        }, "حذف خبر"))),
    visibility(item, "خبر"),
    h("datalist", { id: "tags" }, tags.map((name) => h("option", { value: name }))),
    h("div", { class: "fields" },
      field("عنوان", item, "title", { hint: "نام نمایشگاه را بین دو ستاره بنویسید تا کج شود: \u2066*A Small Ocean Swallowed*\u2069" }),
      field("تاریخ", item, "date", { size: "third", placeholder: "March 25" }),
      field("سال", item, "year", { size: "third" }),
      tag,
      field("مکان و همکاران", item, "venue", { size: "half" }),
      field("متن", item, "text", { rows: 4, hint: MARKUP_HINT }),
      field("لینک", item, "link", { size: "half", dir: "ltr", placeholder: "https://" }),
      field("متن لینک", item, "linkLabel", { size: "half", hint: "اگر خالی باشد، نشانی سایت می‌آید." }),
      picture("عکس خبر", item, "image", { kind: "news", thumbKey: "thumb", optional: true })),
    textPageFields(item, item.title),
  ];
}

function aboutView() {
  const about = content.about;
  return [
    h("div", { class: "head" }, h("h1", null, "دربارهٔ هنرمند")),
    h("div", { class: "fields" },
      field("خط بالای صفحه", about, "line"),
      field("زندگی‌نامه", about, "bio", { rows: 9, hint: MARKUP_HINT }),
      picture("عکس هنرمند", about, "image", { kind: "page" })),
    about.sections.map((section, i) => cvSection(section, i)),
    h("div", { class: "section" }, h("button", {
      type: "button",
      class: "btn",
      onclick: async () => {
        const answer = await ask({ title: "بخش تازه در رزومه", text: "مثل Residencies یا Awards", fields: [{ label: "عنوان بخش" }], yes: "افزودن" });
        if (!answer) return;
        about.sections.push({ title: answer[0], style: "list", groups: [{ label: "", entries: [{ year: "", title: "", detail: "" }] }] });
        changed();
        draw();
      },
    }, "افزودن بخش به رزومه")),
  ];
}

function cvSection(section, position) {
  const sections = content.about.sections;
  const education = section.style === "education";
  const cell = (entry, key, label, placeholder) => {
    const input = h("input", {
      dir: "auto", "aria-label": label, placeholder, value: entry[key],
      oninput: () => { entry[key] = input.value; changed(); },
    });
    return input;
  };
  return h("section", { class: "section" },
    h("div", { class: "head" },
      h("h2", null, h("bdi", null, section.title)),
      h("div", { class: "actions" },
        moveButtons(sections, position),
        iconButton("trash", "حذف این بخش", () => removeFrom(sections, position, "بخش حذف شد.")))),
    field("عنوان بخش", section, "title", { size: "half" }),
    section.groups.map((group) => h("div", { class: "cvgroup" },
      (group.label || section.groups.length > 1) && h("p", { class: "label" }, field("زیرعنوان", group, "label")),
      group.entries.map((entry, i) => h("div", { class: education ? "cv edu" : "cv" },
        !education && cell(entry, "year", "سال", "سال"),
        cell(entry, "title", "عنوان", education ? "مدرک" : "*عنوان*"),
        cell(entry, "detail", "جزئیات", education ? "دانشگاه و سال" : "مکان، شهر"),
        h("div", { class: "tools" }, moveButtons(group.entries, i),
          iconButton("trash", "حذف سطر", () => removeFrom(group.entries, i, "سطر حذف شد."))))),
      h("button", {
        type: "button",
        class: "link",
        onclick: () => {
          group.entries.unshift({ year: "", title: "", detail: "" });
          draw();
        },
      }, "افزودن سطر به بالای فهرست"))));
}

function homeView() {
  return [
    h("div", { class: "head" }, h("h1", null, "صفحهٔ اول")),
    h("div", { class: "fields" },
      picture("عکس تمام‌صفحه", content.home, "image", { kind: "home", hint: "عکس افقی و بزرگ بهتر است: پهنای ۲۰۰۰ پیکسل یا بیشتر." }),
      field("شرح عکس برای گوگل و نابینایان", content.home, "alt", { size: "half" }),
      field("معرفی سایت برای گوگل", content.home, "description", { rows: 2 })),
  ];
}

function historyView() {
  const box = h("div", { class: "rows" }, h("p", { class: "note" }, "در حال خواندن…"));
  api("history").then(({ versions }) => {
    box.replaceChildren(...versions.map((version, i) => {
      const name = version.original ? "سایت پیش از داشبورد" : when(version.at);
      return h("div", { class: "row" },
        h("span", null, i === 0 ? "نسخهٔ فعلی" : ""),
        h("div", null, h("strong", null, name),
          h("p", { class: "note" }, `${fa(version.series)} مجموعه، ${fa(version.works)} اثر، ${fa(version.news)} خبر`)),
        i > 0 && h("button", { type: "button", class: "btn", onclick: () => restore(version, name) }, "برگرداندن"));
    }));
  }, (error) => box.replaceChildren(h("p", { class: "problem" }, error.message)));
  return [
    h("div", { class: "head" }, h("h1", null, "نسخه‌های قبلی")),
    h("p", { class: "note" }, "با هر انتشار یک نسخه نگه داشته می‌شود. نسخهٔ برگردانده‌شده اول پیش‌نویس می‌شود؛ تا دکمهٔ انتشار را نزنید سایت عوض نمی‌شود."),
    h("br"),
    box,
  ];
}

async function restore(version, name) {
  const sure = await ask({ title: `برگرداندن «${name}»`, text: "پیش‌نویس فعلی با این نسخه عوض می‌شود.", yes: "برگرداندن" });
  if (!sure || !(await settle())) return;
  try {
    adopt(await api("restore", { id: version.id, revision }));
    toast("نسخه برگشت. پیش‌نمایش را ببینید و بعد منتشر کنید.");
    go("series");
  } catch (error) {
    toast(error.message, { bad: true });
  }
}

function settingsView() {
  return [
    h("div", { class: "head" }, h("h1", null, "تنظیمات")),
    h("h2", null, "راه‌های تماس"),
    h("p", { class: "note" }, "پایین همهٔ صفحه‌ها و در صفحهٔ About می‌آید."),
    h("br"),
    h("div", { class: "fields" },
      field("ایمیل", content.site, "email", { size: "half", dir: "ltr" }),
      field("شناسهٔ اینستاگرام", content.site, "instagram", { size: "half", dir: "ltr" })),
    h("section", { class: "section" }, h("h2", null, "صفحه‌ها در گوگل"),
      h("div", { class: "fields" },
        field("تیتر صفحهٔ خبرها", content.newsPage, "heading", { size: "half" }),
        field("توضیح صفحهٔ خبرها", content.newsPage, "description", { rows: 2 }),
        field("توضیح صفحهٔ Works", content.works, "description", { rows: 2 }),
        field("توضیح صفحهٔ About", content.about, "description", { rows: 2 }))),
    h("section", { class: "section" }, h("h2", null, "رمز ورود"),
      h("button", { type: "button", class: "btn", onclick: changePassword }, "تغییر رمز")),
  ];
}

async function changePassword() {
  const answer = await ask({
    title: "تغییر رمز",
    text: "رمز تازه باید دست‌کم ۱۰ نویسه باشد. بقیهٔ دستگاه‌ها از داشبورد خارج می‌شوند.",
    fields: [
      { label: "رمز فعلی", type: "password", autocomplete: "current-password" },
      { label: "رمز تازه", type: "password", autocomplete: "new-password", minlength: 10 },
      { label: "تکرار رمز تازه", type: "password", autocomplete: "new-password", minlength: 10 },
    ],
    yes: "تغییر رمز",
  });
  if (!answer) return;
  if (answer[1] !== answer[2]) return toast("رمز تازه و تکرارش یکی نیست.", { bad: true });
  try {
    await api("password", { current: answer[0], new: answer[1] });
    toast("رمز عوض شد.");
  } catch (error) {
    toast(error.message, { bad: true });
  }
}

/* ---------- preview and publishing ---------- */

// Waits until the server has every change.
async function settle() {
  if (await save()) return true;
  toast("پیش‌نویس ذخیره نشد: " + saveError, { bad: true });
  return false;
}

function pages() {
  const list = [["index.html", "صفحهٔ اول"], ["paintings.html", "Works"], ["news.html", "News"], ["about.html", "About"]];
  for (const item of content.series.filter((entry) => entry.visible)) {
    list.push([item.file, item.title]);
    if (item.textPage) list.push([item.textPage.file, item.title + " (Read More)"]);
  }
  for (const item of content.news.filter((entry) => entry.visible && entry.textPage)) {
    list.push([item.textPage.file, plain(item.title) + " (Read More)"]);
  }
  return list;
}

function currentPage() {
  if (view.name === "home") return "index.html";
  if (view.name === "news") return "news.html";
  if (view.name === "about") return "about.html";
  return view.item && view.item.visible ? view.item.file : "paintings.html";
}

async function preview() {
  if (!(await settle())) return;
  const list = pages();
  const frame = h("iframe", { title: "پیش‌نمایش سایت", src: "preview/" + currentPage() });
  const select = h("select", { "aria-label": "صفحه", dir: "auto", onchange: () => { frame.src = "preview/" + select.value; } },
    list.map(([file, name]) => h("option", { value: file }, name)));
  select.value = currentPage();
  const stage = h("div", { class: "stage" }, frame);
  const wide = h("button", { type: "button", class: "btn", "aria-pressed": "true" }, "دسکتاپ");
  const phone = h("button", { type: "button", class: "btn", "aria-pressed": "false" }, "موبایل");
  const size = (small) => {
    stage.classList.toggle("phone", small);
    phone.setAttribute("aria-pressed", String(small));
    wide.setAttribute("aria-pressed", String(!small));
  };
  wide.onclick = () => size(false);
  phone.onclick = () => size(true);
  frame.addEventListener("load", () => {
    const file = frame.contentWindow.location.pathname.split("/").pop();
    if (list.some(([name]) => name === file)) select.value = file;
  });
  const box = dialog("preview",
    h("div", { class: "bar" }, select, wide, phone, h("span", { class: "status pending" }, "پیش‌نمایش؛ هنوز روی سایت نیست"),
      h("button", { type: "button", class: "btn", onclick: () => box.close() }, "بستن")),
    stage);
}

async function publish(force) {
  if (!(await settle())) return;
  const button = document.getElementById("publish");
  button.disabled = true;
  try {
    const state = await api("publish", { revision, force: force === true });
    takeStatus(state);
    toast("منتشر شد. تغییرها الان روی سایت است.", { action: "دیدن سایت", onaction: () => window.open("/" + (currentPage() === "index.html" ? "" : currentPage())) });
    if (view.name === "history") draw();
  } catch (error) {
    if (error.body.code === "outside") {
      const sure = await ask({
        title: "سایت بیرون از داشبورد تغییر کرده",
        text: `این صفحه‌ها مستقیم روی سرور عوض شده‌اند: ${error.body.files.join("، ")}. با انتشار، نسخهٔ داشبورد جای آن‌ها را می‌گیرد. از نسخهٔ فعلی‌شان روی سرور کپی می‌ماند.`,
        yes: "انتشار نسخهٔ داشبورد",
        danger: true,
      });
      if (sure) return publish(true);
    } else {
      toast(error.message, { bad: true });
    }
  } finally {
    drawStatus();
  }
}

async function discard() {
  const sure = await ask({
    title: "کنار گذاشتن پیش‌نویس",
    text: "همهٔ تغییرهای منتشرنشده پاک می‌شود و داشبورد به همان چیزی برمی‌گردد که روی سایت است.",
    yes: "کنار گذاشتن تغییرها",
    danger: true,
  });
  if (!sure) return;
  clearTimeout(saveTimer);
  if (saving) await saving;
  try {
    adopt(await api("discard", { revision }));
    go(view.name);
  } catch (error) {
    toast(error.message, { bad: true });
  }
}

/* ---------- signing in ---------- */

function loginForm(onsuccess) {
  const password = h("input", { type: "password", autocomplete: "current-password", required: true, dir: "ltr" });
  const problem = h("p", { class: "problem", role: "alert", hidden: true });
  const button = h("button", { class: "btn main" }, "ورود");
  return h("form", {
    class: "loginform",
    onsubmit: async (event) => {
      event.preventDefault();
      button.disabled = true;
      problem.hidden = true;
      try {
        await api("login", { password: password.value });
        onsuccess();
      } catch (error) {
        problem.textContent = error.message;
        problem.hidden = false;
        password.select();
      }
      button.disabled = false;
    },
  }, h("label", { class: "field" }, h("span", null, "رمز ورود"), password), problem, h("br"), button);
}

let signingIn = false;
function askToSignInAgain() {
  if (signingIn || !content) return;
  signingIn = true;
  const box = dialog("", h("h2", null, "دوباره وارد شوید"), h("p", { class: "note" }, "تغییرهایتان همین‌جا مانده است."),
    loginForm(() => { box.close(); save(); }));
  box.addEventListener("close", () => { signingIn = false; });
}

async function signOut() {
  if (!(await settle())) return;
  await api("logout", {}).catch(() => {});
  location.reload();
}

function shell() {
  app.replaceChildren(h("div", { class: "frame" },
    h("aside", { class: "side" },
      h("a", { class: "wordmark", href: "/", target: "_blank" }, "YASAMAN NOZARI"),
      h("nav", { "aria-label": "بخش‌ها" }, Object.entries(VIEWS).map(([name, [label]]) =>
        h("button", { type: "button", "data-view": name, onclick: () => go(name) }, label))),
      h("div", { class: "foot" },
        h("a", { href: "/", target: "_blank" }, "دیدن سایت"),
        h("button", { type: "button", class: "link", onclick: signOut }, "خروج"))),
    h("div", null,
      h("div", { class: "bar" },
        h("p", { id: "status", class: "status", role: "status" }),
        h("button", { type: "button", id: "discard", class: "btn quiet", onclick: discard }, "کنار گذاشتن"),
        h("button", { type: "button", class: "btn", onclick: preview }, "پیش‌نمایش"),
        h("button", { type: "button", id: "publish", class: "btn main", onclick: () => publish() }, "انتشار روی سایت")),
      h("main", { class: "view", id: "view" }))));
}

async function start() {
  try {
    const state = await api("state");
    shell();
    adopt(state);
    draw();
  } catch (error) {
    if (error.status === 401) {
      app.replaceChildren(h("div", { class: "login" }, h("span", { class: "wordmark" }, "YASAMAN NOZARI"),
        h("h1", null, "مدیریت سایت"), loginForm(start)));
      app.querySelector("input").focus();
    } else {
      app.replaceChildren(h("p", { class: "boot" }, error.message));
    }
  }
}

if (location.protocol === "http:" && !["localhost", "127.0.0.1"].includes(location.hostname)) {
  location.protocol = "https:";
} else {
  // A photo dropped beside the drop area must not replace the dashboard.
  for (const type of ["dragover", "drop"]) window.addEventListener(type, (event) => event.preventDefault());
  start();
}
