(() => {
  "use strict";

  const DATA_URL = "./data/pulse.json";
  const LAST_GOOD_KEY = "regensburg-pulse:last-good:v1";
  const TZ = "Europe/Berlin";
  const SVG_NS = "http://www.w3.org/2000/svg";

  const SOURCE_INFO = {
    reddit: { name: "Reddit Community", sub: "r/Regensburg · Arctic Shift" },
    events: { name: "Eventportale", sub: "AllEvents & Eventbrite" },
    news: { name: "Lokale Nachrichten", sub: "Google News RSS" },
    last30days: { name: "last30days", sub: "Social-Recherche · Reddit & YouTube" },
  };

  const CATEGORY_LABEL = {
    party: "Party & Szene",
    concert: "Konzerte & Musik",
    culture: "Kultur & Show",
    community: "Community",
    news: "News",
  };

  const TABS = [
    { id: "all", label: "Alles" },
    { id: "new", label: "Neu" },
    { id: "events", label: "Demnächst" },
    { id: "party", label: "Party & Szene" },
    { id: "concert", label: "Konzerte & Musik" },
    { id: "culture", label: "Kultur & Show" },
    { id: "community", label: "Community" },
    { id: "news", label: "News" },
  ];

  const state = {
    data: null,
    filter: "all",
    eventsLimit: 6,
    feedLimit: 8,
    loading: false,
    offline: false,
  };

  const $ = (id) => document.getElementById(id);
  const els = {
    tabs: $("tabs"),
    content: $("content"),
    loadingState: $("loadingState"),
    errorState: $("errorState"),
    staleBanner: $("staleBanner"),
    offlineBanner: $("offlineBanner"),
    reloadBtn: $("reloadBtn"),
    retryBtn: $("retryBtn"),
    asOfBadge: $("asOfBadge"),
    asOfShort: $("asOfShort"),
    updatedAt: $("updatedAt"),
    statsLine: $("statsLine"),
    sourcesLine: $("sourcesLine"),
    highlightsSection: $("highlightsSection"),
    highlightsGrid: $("highlightsGrid"),
    highlightsCount: $("highlightsCount"),
    eventsSection: $("eventsSection"),
    eventsTitle: $("eventsTitle"),
    eventsNote: $("eventsNote"),
    eventsGrid: $("eventsGrid"),
    moreEventsBtn: $("moreEventsBtn"),
    feedSection: $("feedSection"),
    feedTitle: $("feedTitle"),
    feedNote: $("feedNote"),
    feedGrid: $("feedGrid"),
    moreFeedBtn: $("moreFeedBtn"),
    channelsGrid: $("channelsGrid"),
    sourcesList: $("sourcesList"),
    queriesBox: $("queriesBox"),
  };

  // -------------------------------------------------------------------------
  // Kleine DOM- und Formatierungshelfer
  // -------------------------------------------------------------------------

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === "text") node.textContent = String(value);
        else if (key === "class") node.className = value;
        else if (key === "dataset") Object.assign(node.dataset, value);
        else if (key === "style") Object.assign(node.style, value);
        else if (key.startsWith("on") && typeof value === "function") {
          node.addEventListener(key.slice(2).toLowerCase(), value);
        } else if (value === true) node.setAttribute(key, "");
        else node.setAttribute(key, String(value));
      }
    }
    append(node, children);
    return node;
  }

  function append(node, children) {
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
  }

  function svgIcon(name) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const add = (tag, attrs) => {
      const el = document.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
      svg.append(el);
    };
    if (name === "pin") {
      add("path", { d: "M12 21s7-6.1 7-12A7 7 0 1 0 5 9c0 5.9 7 12 7 12Z" });
      add("circle", { cx: "12", cy: "9", r: "2.3" });
    } else if (name === "external") {
      add("path", { d: "M14 4h6v6M20 4l-9 9M10 5H5v14h14v-5" });
    } else {
      add("path", { d: "M5 12h14M13 6l6 6-6 6" });
    }
    return svg;
  }

  function safeUrl(value) {
    if (typeof value !== "string" || !value.trim()) return null;
    try {
      const url = new URL(value, window.location.href);
      return ["http:", "https:"].includes(url.protocol) ? url.href : null;
    } catch {
      return null;
    }
  }

  function normalizeSpace(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function shortText(value, length) {
    const text = normalizeSpace(value);
    if (text.length <= length) return text;
    const cut = text.slice(0, length);
    return cut.slice(0, Math.max(cut.lastIndexOf(" "), length - 15)).replace(/[,;:.\s]+$/, "") + " …";
  }

  function berlinKey(date) {
    const parts = new Intl.DateTimeFormat("de-DE", {
      timeZone: TZ,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(date);
    const get = (type) => parts.find((part) => part.type === type)?.value || "";
    return `${get("year")}-${get("month")}-${get("day")}`;
  }

  function addDays(key, amount) {
    const [y, m, d] = key.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d + amount)).toISOString().slice(0, 10);
  }

  function formatDataDate(iso) {
    const d = new Date(iso);
    const date = new Intl.DateTimeFormat("de-DE", {
      timeZone: TZ,
      weekday: "long",
      day: "2-digit",
      month: "long",
      year: "numeric",
    }).format(d);
    const time = new Intl.DateTimeFormat("de-DE", {
      timeZone: TZ,
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(d);
    return `${date} · ${time} Uhr`;
  }

  function formatClock(iso) {
    return new Intl.DateTimeFormat("de-DE", {
      timeZone: TZ,
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date(iso));
  }

  function relativeTime(iso, now = new Date()) {
    const date = new Date(iso);
    if (!Number.isFinite(date.getTime())) return "";
    const minutes = Math.round((now.getTime() - date.getTime()) / 60000);
    if (minutes < 1) return "gerade eben";
    if (minutes < 60) return `vor ${minutes} Min.`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `vor ${hours} Std.`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `vor ${days} Tag${days === 1 ? "" : "en"}`;
    return new Intl.DateTimeFormat("de-DE", { timeZone: TZ, day: "2-digit", month: "2-digit" }).format(date);
  }

  function eventDateParts(iso) {
    const d = new Date(iso);
    const parts = new Intl.DateTimeFormat("de-DE", {
      timeZone: TZ,
      weekday: "short",
      day: "2-digit",
      month: "short",
    }).formatToParts(d);
    const get = (type) => parts.find((part) => part.type === type)?.value || "";
    return {
      day: get("day"),
      month: get("month").replace(".", "").toUpperCase(),
      weekday: get("weekday"),
    };
  }

  function eventRelativeDay(iso, dateOnly) {
    const d = new Date(iso);
    const today = berlinKey(new Date());
    const day = berlinKey(d);
    const clock = dateOnly ? "" : ` · ${formatClock(iso)} Uhr`;
    if (day === today) return `Heute${clock}`;
    if (day === addDays(today, 1)) return `Morgen${clock}`;
    const parts = eventDateParts(iso);
    const month = parts.month.charAt(0) + parts.month.slice(1).toLowerCase();
    return `${parts.weekday}, ${parts.day}. ${month}${clock}`;
  }

  function formatNumber(value) {
    const n = Number(value) || 0;
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(".", ",")} Mio.`;
    if (n >= 10_000) return `${Math.round(n / 1000)} Tsd.`;
    return new Intl.NumberFormat("de-DE").format(n);
  }

  function initials(label) {
    const words = normalizeSpace(label).split(" ").filter((word) => /^[A-Za-zÄÖÜäöü]/.test(word));
    if (!words.length) return "N";
    if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
    return (words[0][0] + words[1][0]).toUpperCase();
  }

  function categoryLabel(category) {
    return CATEGORY_LABEL[category] || "Fundstück";
  }

  // -------------------------------------------------------------------------
  // Filtern und zählen
  // -------------------------------------------------------------------------

  function isCommunityItem(item) {
    return item.source === "reddit" || /r\/Regensburg|Reddit/i.test(item.sourceLabel || "");
  }

  function entriesForFilter(data, filter) {
    let events = [...data.events];
    let items = [...data.items];
    if (filter === "new") {
      events = events.filter((entry) => entry.isNew);
      items = items.filter((entry) => entry.isNew);
    } else if (filter === "events") {
      items = [];
    } else if (filter === "community") {
      events = [];
      items = items.filter(isCommunityItem);
    } else if (filter === "news") {
      events = [];
      items = items.filter((entry) => entry.kind === "news");
    } else if (["party", "concert", "culture"].includes(filter)) {
      events = events.filter((entry) => entry.category === filter);
      items = items.filter((entry) => entry.category === filter);
    }
    events.sort((a, b) => String(a.eventStart || "").localeCompare(String(b.eventStart || "")));
    const kindOrder = { comment: 0, post: 1, video: 2, news: 3 };
    if (filter === "all" || filter === "community") {
      // Die seltenen Community-Hinweise sind der eigentliche Mehrwert –
      // Nachrichten stehen direkt danach und bleiben über „Mehr anzeigen“ erreichbar.
      items.sort(
        (a, b) =>
          (kindOrder[a.kind] ?? 9) - (kindOrder[b.kind] ?? 9) ||
          String(b.publishedAt || "").localeCompare(String(a.publishedAt || ""))
      );
    } else {
      items.sort((a, b) => String(b.publishedAt || "").localeCompare(String(a.publishedAt || "")));
    }
    return { events, items };
  }

  function tabCount(data, id) {
    if (id === "all") return data.items.length + data.events.length;
    if (id === "new") return data.items.filter((x) => x.isNew).length + data.events.filter((x) => x.isNew).length;
    if (id === "events") return data.events.length;
    if (id === "community") return data.items.filter(isCommunityItem).length;
    if (id === "news") return data.items.filter((x) => x.kind === "news").length;
    return data.events.filter((x) => x.category === id).length + data.items.filter((x) => x.category === id).length;
  }

  // -------------------------------------------------------------------------
  // Karten
  // -------------------------------------------------------------------------

  function categoryChip(category) {
    return h("span", { class: `category-chip ${category}`, text: categoryLabel(category) });
  }

  function newBadge() {
    return h("span", { class: "new-badge", text: "Neu" });
  }

  function eventCard(event) {
    const parts = eventDateParts(event.eventStart);
    const url = safeUrl(event.url);
    const dateBlock = h(
      "div",
      { class: "event-date", "aria-hidden": "true" },
      h("span", { class: "event-day", text: parts.day }),
      h("span", { class: "event-month", text: parts.month }),
      !event.dateOnly ? h("span", { class: "event-time", text: formatClock(event.eventStart) }) : null
    );
    const title = h("h3", { text: event.title });
    const titleNode = url
      ? h(
          "a",
          {
            class: "event-link",
            href: url,
            target: "_blank",
            rel: "noopener noreferrer",
            "aria-label": `${event.title} – Termin öffnen`,
          },
          title
        )
      : title;
    const venueText = normalizeSpace(event.venue || "Regensburg");
    const excerpt = normalizeSpace(event.excerpt || "");
    const footer = h(
      "div",
      { class: "event-footer" },
      h("span", { class: "event-source", text: event.sourceLabel || "Eventportal" }),
      url
        ? h(
            "a",
            { class: "event-open", href: url, target: "_blank", rel: "noopener noreferrer" },
            "Termin ansehen",
            svgIcon("external")
          )
        : h("span", { class: "event-open", text: "Beim Veranstalter prüfen" })
    );
    return h(
      "article",
      { class: "event-card", dataset: { category: event.category || "culture" } },
      dateBlock,
      h(
        "div",
        { class: "event-body" },
        h("div", { class: "card-topline" }, categoryChip(event.category), event.isNew ? newBadge() : null),
        titleNode,
        h("p", { class: "event-venue" }, svgIcon("pin"), h("span", { text: venueText })),
        excerpt && !/^Termin im Eventportal/.test(excerpt) ? h("p", { class: "event-excerpt", text: excerpt }) : null,
        footer
      )
    );
  }

  function engagementNode(item) {
    const e = item.engagement || {};
    const parts = [];
    if (Number(e.points) > 0) parts.push(h("span", null, h("b", { text: formatNumber(e.points) }), " Punkte"));
    if (Number(e.comments) > 0) parts.push(h("span", null, h("b", { text: formatNumber(e.comments) }), " Kommentare"));
    if (Number(e.views) > 0) parts.push(h("span", null, h("b", { text: formatNumber(e.views) }), " Aufrufe"));
    return parts.length ? h("div", { class: "engagement" }, parts) : null;
  }

  function sourceLink(url, label = "Original öffnen") {
    const safe = safeUrl(url);
    if (!safe) return null;
    return h(
      "a",
      { class: "source-link", href: safe, target: "_blank", rel: "noopener noreferrer" },
      label,
      svgIcon("external")
    );
  }

  function feedCard(item) {
    const isComment = item.kind === "comment";
    const isNews = item.kind === "news";
    const isLast30days = item.source === "last30days";
    const markText = isComment ? "T" : isNews ? initials(item.sourceLabel) : isLast30days ? "30" : item.kind === "video" ? "YT" : "R";
    const markClass = isComment
      ? "source-mark comment"
      : isLast30days || item.kind === "video"
        ? "source-mark last30days"
        : isNews
          ? "source-mark news"
          : "source-mark";
    const sourceTitle = isComment
      ? "Community-Tipp"
      : isNews
        ? item.sourceLabel || "Lokale Nachricht"
        : isLast30days
          ? "last30days · Social-Suche"
          : item.sourceLabel || "r/Regensburg";
    const sourceSub = isComment
      ? item.sourceLabel || "r/Regensburg"
      : isNews
        ? "Lokale Nachrichten"
        : isLast30days
          ? "Social-Recherche"
          : "r/Regensburg · Community";
    const top = h(
      "div",
      { class: "feed-card-top" },
      h("span", { class: markClass, "aria-hidden": "true", text: markText }),
      h(
        "div",
        { class: "feed-source" },
        h("strong", { text: sourceTitle }),
        h("span", { text: sourceSub })
      ),
      h("span", { class: "feed-time", text: relativeTime(item.publishedAt), title: formatDataDate(item.publishedAt) })
    );
    const heading = isComment ? h("h3", { text: item.excerpt }) : h("h3", { text: item.title });
    const body = [];
    if (!isComment && item.excerpt) body.push(h("p", { class: "feed-excerpt", text: item.excerpt }));
    if (isComment && item.context) {
      body.push(h("p", { class: "comment-context", text: `Aus dem Thread „${item.context}“` }));
    }
    const tags = Array.isArray(item.tags) && item.tags.length
      ? h("div", { class: "tag-row" }, item.tags.slice(0, 4).map((tag) => h("span", { class: "tag", text: tag })))
      : null;
    return h(
      "article",
      { class: `feed-card${isComment ? " comment-card" : ""}` },
      top,
      h("div", { class: "card-topline" }, categoryChip(item.category), item.isNew ? newBadge() : null),
      heading,
      body,
      tags,
      h("div", { class: "feed-footer" }, engagementNode(item), sourceLink(item.url, isComment ? "Im Thread lesen" : "Original öffnen"))
    );
  }

  function highlightCard(item, isEvent) {
    const url = safeUrl(item.url);
    const tag = isEvent ? `Termin · ${categoryLabel(item.category)}` : `${categoryLabel(item.category)} · ${shortText(item.sourceLabel, 28)}`;
    const inner = [
      h("div", { class: "highlight-top" }, h("span", { text: tag }), h("span", { text: "NEU" })),
      h("h3", { text: item.title }),
      h("span", { class: "highlight-arrow", text: "→", "aria-hidden": "true" }),
    ];
    return url
      ? h("a", { class: "highlight-card", href: url, target: "_blank", rel: "noopener noreferrer" }, inner)
      : h("article", { class: "highlight-card" }, inner);
  }

  // -------------------------------------------------------------------------
  // Rendern
  // -------------------------------------------------------------------------

  function renderTabs() {
    if (!state.data) return;
    const buttons = TABS.map((tab) => {
      const count = tabCount(state.data, tab.id);
      return h(
        "button",
        {
          class: "tab",
          type: "button",
          "aria-pressed": state.filter === tab.id ? "true" : "false",
          onclick: () => setFilter(tab.id),
        },
        h("span", { text: tab.label }),
        h("span", { class: "tab-count", text: formatNumber(count) })
      );
    });
    els.tabs.replaceChildren(...buttons);
  }

  function renderHighlights() {
    const data = state.data;
    const show = state.filter === "all";
    const fresh = [];
    for (const event of data.events.filter((entry) => entry.isNew)) fresh.push({ item: event, event: true });
    for (const item of data.items.filter((entry) => entry.isNew && entry.kind !== "comment")) {
      fresh.push({ item, event: false });
    }
    els.highlightsSection.hidden = !show || fresh.length === 0;
    if (els.highlightsSection.hidden) return;
    const chosen = fresh.slice(0, 3);
    els.highlightsGrid.replaceChildren(...chosen.map(({ item, event }) => highlightCard(item, event)));
    els.highlightsCount.textContent = `${fresh.length} neue Highlights · insgesamt ${data.stats.new} neu im Radar`;
  }

  function renderEvents(data, entries) {
    const filter = state.filter;
    const show = filter !== "news" && filter !== "community";
    els.eventsSection.hidden = !show;
    if (!show) return;
    const label = CATEGORY_LABEL[filter];
    els.eventsTitle.textContent = filter === "all" || filter === "new" ? "Was ansteht" : filter === "events" ? "Alle Termine" : `${label} – demnächst`;
    els.eventsNote.textContent =
      filter === "events"
        ? `${entries.length} Termine in den nächsten 45 Tagen · nach Datum sortiert`
        : filter === "new"
          ? `${entries.length} neu gefundene Termine`
          : `${entries.length} Termine · aus mehreren Quellen statt nur einem Kalender`;
    if (!entries.length) {
      els.eventsGrid.replaceChildren(
        h("div", { class: "empty-small", text: filter === "new" ? "Heute sind noch keine neuen Termine dazugekommen." : "In diesem Bereich stehen gerade keine Termine." })
      );
      els.moreEventsBtn.hidden = true;
      return;
    }
    const limit = state.eventsLimit;
    els.eventsGrid.replaceChildren(...entries.slice(0, limit).map(eventCard));
    const rest = entries.length - limit;
    els.moreEventsBtn.hidden = rest <= 0;
    if (rest > 0) {
      els.moreEventsBtn.textContent = `Weitere ${Math.min(12, rest)} Termine anzeigen`;
      els.moreEventsBtn.onclick = () => {
        state.eventsLimit += 12;
        render();
      };
    }
  }

  function renderFeed(data, entries) {
    const filter = state.filter;
    const show = filter !== "events";
    els.feedSection.hidden = !show;
    if (!show) return;
    const label = CATEGORY_LABEL[filter];
    els.feedTitle.textContent =
      filter === "all" || filter === "new"
        ? "Aus der Community & Stadt"
        : filter === "community"
          ? "Aus der Regensburger Community"
          : filter === "news"
            ? "Lokale Nachrichten & Ankündigungen"
            : `${label} · gerade aufgeschnappt`;
    els.feedNote.textContent =
      filter === "all" || filter === "community"
        ? `${entries.length} Fundstücke · Community-Tipps zuerst · mit Originalquelle`
        : `${entries.length} Fundstücke · neueste zuerst · mit Originalquelle`;
    if (!entries.length) {
      els.feedGrid.replaceChildren(
        h("div", { class: "empty-small", text: filter === "new" ? "Heute ist noch nichts Neues aufgetaucht." : "In diesem Bereich gibt es gerade keine Fundstücke." })
      );
      els.moreFeedBtn.hidden = true;
      return;
    }
    const limit = state.feedLimit;
    els.feedGrid.replaceChildren(...entries.slice(0, limit).map(feedCard));
    const rest = entries.length - limit;
    els.moreFeedBtn.hidden = rest <= 0;
    if (rest > 0) {
      els.moreFeedBtn.textContent = `Weitere ${Math.min(10, rest)} Fundstücke anzeigen`;
      els.moreFeedBtn.onclick = () => {
        state.feedLimit += 10;
        render();
      };
    }
  }

  function renderSources() {
    const data = state.data;
    const rows = data.sources.map((source) => {
      const info = SOURCE_INFO[source.id] || { name: source.id, sub: "" };
      return h(
        "div",
        { class: `source-row${source.ok ? "" : " is-bad"}` },
        h("span", { class: "source-dot", "aria-hidden": "true" }),
        h(
          "div",
          null,
          h("strong", { text: `${info.name} · ${source.ok ? "OK" : "gestört"}` }),
          h("p", { text: `${info.sub}${info.sub ? " · " : ""}${source.detail}` })
        )
      );
    });
    els.sourcesList.replaceChildren(...rows);
  }

  function renderChannels() {
    const data = state.data;
    const cards = (data.channels || []).map((channel) => {
      const url = safeUrl(channel.url);
      const content = [
        h("strong", { text: channel.name }),
        h("p", { text: channel.description }),
        h("span", { text: "Öffnen →" }),
      ];
      return url
        ? h("a", { class: "channel-card", href: url, target: "_blank", rel: "noopener noreferrer" }, content)
        : h("div", { class: "channel-card" }, content);
    });
    els.channelsGrid.replaceChildren(...cards);
    const queries = data.last30days?.queries || [];
    els.queriesBox.replaceChildren(...queries.map((query) => h("span", { class: "query-chip", text: `last30days · ${query}` })));
  }

  function renderMeta() {
    const data = state.data;
    const generated = new Date(data.generatedAt);
    const ageHours = Math.max(0, (Date.now() - generated.getTime()) / 3_600_000);
    const full = formatDataDate(data.generatedAt);
    els.updatedAt.textContent = full;
    els.statsLine.textContent = `${data.stats.items} Fundstücke · ${data.stats.events} Termine`;
    els.sourcesLine.textContent = `${data.stats.sourcesOk} von ${data.stats.sourcesTotal} Quellen erreichbar`;
    els.asOfShort.textContent = `${formatClock(data.generatedAt)} Uhr`;
    els.asOfBadge.title = `Letzte Aktualisierung: ${full}`;
    els.asOfBadge.classList.toggle("is-stale", ageHours > 36);
    els.asOfBadge.classList.toggle("is-error", ageHours > 72);
    const stale = ageHours > 36;
    els.staleBanner.hidden = !stale;
    if (stale) {
      const days = Math.floor(ageHours / 24);
      els.staleBanner.textContent =
        days >= 1
          ? `Der letzte erfolgreiche Abruf ist ${days} Tag${days === 1 ? "" : "e"} her. Die tägliche Automatik war möglicherweise nicht erreichbar.`
          : `Der letzte erfolgreiche Abruf ist ${Math.round(ageHours)} Stunden her. Die tägliche Automatik war möglicherweise nicht erreichbar.`;
    }
    els.offlineBanner.hidden = !state.offline;
    if (state.offline) els.offlineBanner.textContent = "Keine Verbindung – du siehst den zuletzt auf diesem Gerät gespeicherten Stand.";
  }

  function render() {
    if (!state.data) return;
    renderMeta();
    renderTabs();
    renderHighlights();
    const { events, items } = entriesForFilter(state.data, state.filter);
    renderEvents(state.data, events);
    renderFeed(state.data, items);
    renderSources();
    renderChannels();
  }

  function setFilter(id) {
    state.filter = id;
    state.eventsLimit = id === "events" ? 12 : 6;
    state.feedLimit = id === "all" ? 8 : 10;
    render();
    const anchor = $("fundstuecke");
    if (anchor) anchor.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // -------------------------------------------------------------------------
  // Laden, Offline-Fallback, PWA
  // -------------------------------------------------------------------------

  async function fetchData(manual = false) {
    if (state.loading) return;
    state.loading = true;
    els.reloadBtn.classList.add("is-loading");
    els.reloadBtn.disabled = true;
    if (!state.data) {
      els.loadingState.hidden = false;
      els.errorState.hidden = true;
    }
    try {
      const response = await fetch(`${DATA_URL}?t=${Date.now()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (!data || !Array.isArray(data.items) || !Array.isArray(data.events) || !data.stats) {
        throw new Error("Ungültiger Datenstand");
      }
      state.data = data;
      state.offline = false;
      try {
        window.localStorage.setItem(LAST_GOOD_KEY, JSON.stringify(data));
      } catch {
        // Privater Modus o. Ä. – die Seite funktioniert auch ohne lokalen Speicher.
      }
      els.errorState.hidden = true;
      els.loadingState.hidden = true;
      els.content.hidden = false;
      render();
    } catch (error) {
      let cached = null;
      try {
        const raw = window.localStorage.getItem(LAST_GOOD_KEY);
        if (raw) cached = JSON.parse(raw);
      } catch {
        cached = null;
      }
      if (cached?.items?.length || cached?.events?.length) {
        state.data = cached;
        state.offline = true;
        els.loadingState.hidden = true;
        els.errorState.hidden = true;
        els.content.hidden = false;
        render();
      } else if (!state.data || manual) {
        els.loadingState.hidden = true;
        els.errorState.hidden = false;
      }
    } finally {
      state.loading = false;
      els.reloadBtn.classList.remove("is-loading");
      els.reloadBtn.disabled = false;
    }
  }

  els.reloadBtn.addEventListener("click", () => fetchData(true));
  els.retryBtn.addEventListener("click", () => fetchData(true));

  // Stiller Minuten-Takt: hält Alterswarnung und relative Zeiten aktuell.
  window.setInterval(() => {
    if (state.data) renderMeta();
  }, 60_000);

  fetchData();

  if ("serviceWorker" in navigator) {
    window.addEventListener(
      "load",
      () => navigator.serviceWorker.register("./sw.js").catch(() => undefined),
      { once: true }
    );
  }
})();
