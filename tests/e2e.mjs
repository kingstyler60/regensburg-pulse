#!/usr/bin/env node
/** Browser-Prüfung gegen die lokale oder öffentliche Seite. */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const url = process.env.E2E_URL || "http://127.0.0.1:8765/regensburg-pulse/";
const executablePath = [
  process.env.CHROMIUM_PATH,
  "C:\\Program Files\\BraveSoftware\\Brave-Browser\\Application\\brave.exe",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean).find((candidate) => fs.existsSync(candidate));
if (!executablePath) {
  console.error("Kein Chromium-basierter Browser gefunden (CHROMIUM_PATH setzen).");
  process.exit(1);
}
const outDir = path.join(root, "test-results");
fs.mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({ executablePath, headless: true });
const problems = [];
let expectingOffline = false;

async function makePage(viewport, mobile = false) {
  const context = await browser.newContext({
    viewport,
    locale: "de-DE",
    timezoneId: "Europe/Berlin",
    isMobile: mobile,
    hasTouch: mobile,
    deviceScaleFactor: mobile ? 2 : 1,
    serviceWorkers: "allow",
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("console", (msg) => {
    if (msg.type() === "error" && !(expectingOffline && msg.text().includes("ERR_FAILED"))) {
      problems.push(`console: ${msg.text()}`);
    }
  });
  page.on("requestfailed", (request) => {
    const expected = expectingOffline && request.url().includes("/data/pulse.json");
    if (!expected && !request.failure()?.errorText?.includes("ERR_INTERNET_DISCONNECTED")) {
      problems.push(`requestfailed: ${request.url()} ${request.failure()?.errorText}`);
    }
  });
  return { context, page };
}

function check(condition, text) {
  if (!condition) throw new Error(text);
  console.log(`  OK  ${text}`);
}

async function ready(page) {
  await page.goto(url, { waitUntil: "networkidle", timeout: 60000 });
  await page.getByRole("heading", { name: /Was läuft in Regensburg/ }).waitFor({ timeout: 20000 });
  await page.locator("#content").waitFor({ state: "visible", timeout: 20000 });
  await page.locator(".event-card").first().waitFor({ timeout: 20000 });
}

async function scrollThrough(page) {
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  for (let y = 0; y < height; y += 650) {
    await page.evaluate((top) => window.scrollTo(0, top), y);
    await page.waitForTimeout(25);
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
}

console.log(`Browser-Test: ${url}`);
console.log(`Browser: ${executablePath}`);
try {
  console.log("\nDesktop (1440 × 1000)");
  {
    const { context, page } = await makePage({ width: 1440, height: 1000 });
    await ready(page);
    const stats = await page.locator("#statsLine").innerText();
    check(/Fundstücke/.test(stats) && /Termine/.test(stats), `Daten sind da: ${stats}`);
    check((await page.getByText("Die Fundstücke konnten nicht geladen werden.").isVisible().catch(() => false)) === false, "Keine Fehlermeldung");
    check((await page.locator(".tab").count()) === 8, "Acht Filter sind vorhanden");
    check((await page.locator(".event-card").count()) === 6, "Startansicht zeigt sechs kommende Termine");
    check((await page.locator(".feed-card").count()) === 8, "Startansicht zeigt acht aktuelle Fundstücke");
    check((await page.locator(".source-row").count()) === 4, "Vier Quellengruppen werden angezeigt");
    check((await page.locator("#sourcesList").innerText()).includes("last30days"), "last30days ist sichtbar als Quelle integriert");
    check((await page.locator(".channel-card").count()) === 4, "Vier von der Community empfohlene Kanäle sind verlinkt");
    const links = await page.locator("a[href]").evaluateAll((nodes) => nodes.map((node) => node.href));
    check(links.every((href) => href.startsWith("https://") || href.startsWith("http://")), "Alle Links sind normale Web-Adressen");
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), "Kein horizontales Überlaufen");

    const manifestHref = await page.locator('link[rel="manifest"]').getAttribute("href");
    const manifestUrl = new URL(manifestHref, page.url()).href;
    const manifestResponse = await context.request.get(manifestUrl);
    check(manifestResponse.ok(), "PWA-Manifest ist erreichbar");
    const manifest = await manifestResponse.json();
    check(manifest.display === "standalone", "App ist als installierbare PWA angelegt");
    for (const icon of manifest.icons) {
      const res = await context.request.get(new URL(icon.src, manifestUrl).href);
      check(res.ok(), `Icon ${icon.src} ist erreichbar`);
    }

    await page.getByRole("button", { name: /^Demnächst/ }).click();
    await page.waitForTimeout(250);
    check(await page.locator("#eventsSection").isVisible(), "Filter „Demnächst“ zeigt Termine");
    check(!(await page.locator("#feedSection").isVisible()), "Filter „Demnächst“ blendet den News-Feed aus");
    const eventCount = await page.locator(".event-card").count();
    check(eventCount === 12, "Termin-Ansicht zeigt zunächst zwölf Einträge");
    await page.locator("#moreEventsBtn").click();
    check((await page.locator(".event-card").count()) > eventCount, "Weitere Termine lassen sich nachladen");

    await page.getByRole("button", { name: /^Community/ }).click();
    await page.waitForTimeout(200);
    check(!(await page.locator("#eventsSection").isVisible()), "Community-Filter zeigt nur Community-Fundstücke");
    check((await page.locator(".feed-card").count()) > 0, "Community-Filter hat Einträge");

    await page.getByRole("button", { name: /^News/ }).click();
    await page.waitForTimeout(200);
    check((await page.locator(".feed-card").count()) > 0, "News-Filter hat Einträge");

    await page.getByRole("button", { name: /^Alles/ }).click();
    await page.waitForTimeout(300);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: path.join(outDir, "desktop.png"), fullPage: false });
    await scrollThrough(page);
    await page.screenshot({ path: path.join(outDir, "desktop-full.png"), fullPage: true });

    await page.evaluate(() => navigator.serviceWorker?.ready);
    await page.waitForTimeout(1000);
    await page.reload({ waitUntil: "networkidle" });
    await page.locator(".event-card").first().waitFor({ timeout: 20000 });
    expectingOffline = true;
    await context.setOffline(true);
    await page.reload({ waitUntil: "domcontentloaded", timeout: 30000 });
    await page.locator("#content").waitFor({ state: "visible", timeout: 20000 });
    await page.locator(".event-card").first().waitFor({ timeout: 20000 });
    check(!(await page.locator("#errorState").isVisible()), "Offline-Fallback zeigt gespeicherte Regensburg-Pulse-Daten");
    await context.setOffline(false);
    expectingOffline = false;
    await context.close();
  }

  console.log("\nSmartphone (390 × 844, Touch, 2× Pixel)");
  {
    const { context, page } = await makePage({ width: 390, height: 844 }, true);
    await ready(page);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), "Kein horizontales Überlaufen auf dem Smartphone");
    check((await page.locator(".event-card").count()) === 6, "Mobile Startansicht zeigt sechs Termine");
    await page.screenshot({ path: path.join(outDir, "mobile-top.png"), fullPage: false });
    await page.getByRole("button", { name: /^Demnächst/ }).click();
    await page.waitForTimeout(350);
    check(await page.locator("#eventsSection").isVisible(), "Mobile Filter funktionieren");
    await page.getByRole("button", { name: /^Alles/ }).click();
    await page.waitForTimeout(350);
    await scrollThrough(page);
    await page.screenshot({ path: path.join(outDir, "mobile-full.png"), fullPage: true });
    await context.close();
  }

  if (problems.length) {
    console.error("\nBrowser-Fehler:");
    for (const problem of [...new Set(problems)]) console.error(`  - ${problem}`);
    process.exitCode = 1;
  } else {
    console.log("\nAlle Browser-Tests erfolgreich. Screenshots in test-results/.");
  }
} catch (error) {
  console.error(`\nBrowser-Test fehlgeschlagen: ${error instanceof Error ? error.stack || error.message : error}`);
  for (const problem of [...new Set(problems)]) console.error(`  - ${problem}`);
  process.exitCode = 1;
} finally {
  await browser.close();
}
