import { chromium } from "playwright";
import {
  getHookScriptSource,
  getScriptSource,
  getZipScriptSource,
} from "single-file-cli/lib/single-file-script.js";

async function readRequest() {
  let input = "";
  for await (const chunk of process.stdin) {
    input += chunk;
  }
  return JSON.parse(input);
}

async function capture(request) {
  const browser = await chromium.launch({ headless: true });

  try {
    const context = await browser.newContext();
    const page = await context.newPage();

    const hookScript = getHookScriptSource();
    const singleFileScript = await getScriptSource({});

    // Install the SingleFile hooks before the page's own scripts execute.
    await page.addInitScript({
      content: `${hookScript}\n${singleFileScript}\nwindow.singlefile = singlefile;`,
    });

    await page.goto(request.url, {
      waitUntil: request.waitUntil || "networkidle",
      timeout: request.timeout || 60_000,
    });

    if (request.waitAfterLoad > 0) {
      await page.waitForTimeout(request.waitAfterLoad);
    }

    const pageData = await page.evaluate(
      async ({ options, zipScript }) =>
        window.singlefile.getPageData({ ...options, zipScript }),
      {
        options: {
          removeHiddenElements: true,
          removeUnusedStyles: true,
          removeUnusedFonts: true,
          removeImports: true,
          removeScripts: true,
          blockScripts: true,
          compressHTML: true,
          removeAlternativeFonts: true,
          removeAlternativeMedias: true,
          removeAlternativeImages: true,
          groupDuplicateImages: true,
          ...(request.options || {}),
        },
        zipScript: getZipScriptSource(),
      },
    );

    return {
      content: pageData.content,
      title: pageData.title || (await page.title()),
      url: page.url(),
    };
  } finally {
    await browser.close();
  }
}

try {
  const request = await readRequest();
  const result = await capture(request);
  process.stdout.write(JSON.stringify(result));
} catch (error) {
  process.stderr.write(error?.stack || String(error));
  process.stdout.write(JSON.stringify({ error: error?.message || String(error) }));
  process.exitCode = 1;
}
