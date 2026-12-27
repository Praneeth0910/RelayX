import { expect, test } from "@playwright/test";

async function mockOperatorMetrics(
  page: import("@playwright/test").Page,
  response: { status: number; body?: unknown; abort?: boolean },
): Promise<() => number> {
  let requestCount = 0;
  await page.route("**/*", async (route) => {
    const request = route.request();
    const requestUrl = new URL(request.url());
    if (request.method() !== "GET" || requestUrl.pathname !== "/api/v1/ops/metrics") {
      await route.continue();
      return;
    }

    requestCount += 1;
    if (response.abort) {
      await route.abort();
      return;
    }

    await route.fulfill({
      status: response.status,
      contentType: "application/json",
      body: JSON.stringify(response.body),
    });
  });
  return () => requestCount;
}

test("root entry page routes to the synthetic RelayX workspaces", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/RelayX/);
  await expect(
    page.getByRole("heading", { name: "A clearer path through delivery exceptions." }),
  ).toBeVisible();
  await expect(page.getByText("Synthetic preview · no live operations", { exact: true })).toBeVisible();
  await expect(page.getByText(/does not contact customers, access real shipment records/)).toBeVisible();

  await expect(page.getByRole("link", { name: "Open operations overview" })).toHaveAttribute("href", "/dashboard");
  await expect(page.getByRole("link", { name: "Browse the queue" })).toHaveAttribute("href", "/queue");
  await expect(page.getByRole("link", { name: "Try the chat" })).toHaveAttribute("href", "/chat");

  const overflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflowsViewport).toBe(false);
});

test("operations preview clearly identifies its disconnected state", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page).toHaveTitle(/RelayX/);
  await expect(page.getByRole("heading", { name: "Recovery overview" })).toBeVisible();
  await expect(page.getByText("Preview only.", { exact: false })).toBeVisible();
  await expect(page.locator(".workspace-intro__foot").getByText("Synthetic preview", { exact: true })).toBeVisible();
  await expect(page.locator(".workspace-intro__foot").getByText("Preview workspace · example records only, no live operational feed.")).toBeVisible();
  await expect(page.getByText("No live operational feed connected", { exact: true })).toBeVisible();
});

test("operations navigation reaches the typed synthetic queue", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Clients" }).click();
  await expect(page).toHaveURL(new RegExp("/queue$"));
  await expect(page.getByRole("heading", { name: "Clients & conversations" })).toBeVisible();
  await expect(page.getByText("DEMO / SYNTHETIC DATA", { exact: false })).toBeVisible();
  await expect(page.getByText(/local fixtures/)).toBeVisible();
});

test("customer surface identifies the current synthetic web-chat preview", async ({ page }) => {
  await page.goto("/chat");
  await expect(
    page.getByRole("heading", { name: "Let’s get your delivery back on track." }),
  ).toBeVisible();
  await expect(page.getByText(/Synthetic customer and message fixture/)).toBeVisible();
  await expect(
    page.getByText(/does not send a real message, access a shipment, or call the TMS/),
  ).toBeVisible();
});

test("operations shell supports keyboard skip navigation without viewport overflow", async ({ page }) => {
  await page.goto("/dashboard");
  await page.keyboard.press("Tab");

  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
  await expect(page.getByRole("navigation", { name: "Primary navigation" })).toBeVisible();

  const overflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflowsViewport).toBe(false);
});

test("customer shell provides keyboard skip navigation", async ({ page }) => {
  await page.goto("/chat");
  await page.keyboard.press("Tab");

  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#customer-main")).toBeFocused();
});

test("customer and operations navigation stay isolated without viewport overflow", async ({ page }) => {
  await page.goto("/chat");
  await expect(page.locator('a[href="/dashboard"]')).toHaveCount(0);
  await expect(page.locator('a[href="/queue"]')).toHaveCount(0);
  await expect(page.locator('a[href="/settings/brands"]')).toHaveCount(0);

  const customerOverflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(customerOverflowsViewport).toBe(false);

  await page.goto("/dashboard");
  await expect(page.locator('a[href="/chat"]')).toHaveCount(0);

  const operationsOverflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(operationsOverflowsViewport).toBe(false);
});


test("dashboard shows fixture-derived synthetic case count and keeps operational outcomes unknown", async ({ page }) => {
  await page.goto("/dashboard");
  const fixtureMetric = page.getByTestId("metric-card").filter({ hasText: "Synthetic cases in preview" });
  await expect(fixtureMetric).toContainText("4");
  await expect(fixtureMetric).toContainText("Synthetic preview");
  await expect(fixtureMetric).toContainText("not a live client or conversation count");

  for (const label of ["Contacted", "Recovery secured", "Resolved", "Rescued", "Cost per rescued shipment"]) {
    const labelNode = page.getByTestId("metric-card-label").getByText(label, { exact: true });
    const card = page.getByTestId("metric-card").filter({ has: labelNode });
    await expect(card).toHaveCount(1);
    await expect(card).toContainText("Not yet known");
  }
});

test("root entry page provides a keyboard skip link to the preview destinations", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Skip to preview destinations" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#explore")).toBeFocused();
});

test("workspace pages keep their own title and stay usable without sideways scrolling on a small phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 760 });

  const assertNoHorizontalScroll = async (route: string) => {
    const diagnostics = await page.evaluate(() => {
      const viewport = document.documentElement.clientWidth;
      const overflowingElements = Array.from(document.body.querySelectorAll("*"))
        .map((element) => {
          const rect = element.getBoundingClientRect();
          if (rect.width <= 0 || rect.right <= viewport + 0.5 || rect.left >= viewport) {
            return null;
          }

          const style = window.getComputedStyle(element);
          const classValue =
            typeof element.className === "string"
              ? element.className
              : element.getAttribute("class") ?? "";

          return {
            element: element.tagName.toLowerCase(),
            id: element.id || null,
            className: classValue.toString().slice(0, 180),
            bounds: {
              left: Number(rect.left.toFixed(2)),
              right: Number(rect.right.toFixed(2)),
              width: Number(rect.width.toFixed(2)),
            },
            sizing: {
              display: style.display,
              position: style.position,
              minWidth: style.minWidth,
              width: style.width,
              flex: style.flex,
              overflowX: style.overflowX,
              clientWidth: element.clientWidth,
              scrollWidth: element.scrollWidth,
            },
          };
        })
        .filter((item): item is NonNullable<typeof item> => item !== null)
        .sort((left, right) => right.bounds.right - left.bounds.right);

      return {
        viewport,
        documentWidth: document.documentElement.scrollWidth,
        bodyWidth: document.body.scrollWidth,
        overflowingElements: overflowingElements.slice(0, 30),
      };
    });

    await test.info().attach(
      `horizontal-overflow-${route.replaceAll("/", "-") || "home"}.json`,
      {
        body: JSON.stringify(diagnostics, null, 2),
        contentType: "application/json",
      },
    );

    expect(
      diagnostics.documentWidth,
      `Document overflows at 320px on ${route}. Element bounds: ${JSON.stringify(diagnostics.overflowingElements)}`,
    ).toBeLessThanOrEqual(diagnostics.viewport);
    expect(
      diagnostics.bodyWidth,
      `Body overflows at 320px on ${route}. Element bounds: ${JSON.stringify(diagnostics.overflowingElements)}`,
    ).toBeLessThanOrEqual(diagnostics.viewport);
  };

  await page.goto("/dashboard");
  await expect(page).toHaveTitle("Operations overview · RelayX");
  await assertNoHorizontalScroll("/dashboard");

  const nav = page.locator(".primary-nav");
  await expect(nav).toBeVisible();
  await expect(nav).toHaveCSS("overflow-x", "visible");
  await expect(nav.locator("a")).toHaveCount(3);

  const actionButtons = page.locator(".button:visible, .primaryAction:visible, .secondaryAction:visible");
  const actionCount = await actionButtons.count();
  for (let index = 0; index < actionCount; index += 1) {
    await expect(actionButtons.nth(index)).toHaveCSS("white-space", "nowrap");
  }

  await page.keyboard.press("Tab");
  const focused = await page.evaluate(() => {
    const active = document.activeElement;
    if (!active) return null;
    const style = window.getComputedStyle(active);
    return { outlineStyle: style.outlineStyle, outlineWidth: style.outlineWidth };
  });
  expect(focused?.outlineStyle).not.toBe("none");
  expect(Number.parseFloat(focused?.outlineWidth ?? "0")).toBeGreaterThanOrEqual(3);

  await page.goto("/queue");
  await expect(page).toHaveTitle("Client conversations · RelayX");
  await assertNoHorizontalScroll("/queue");

  await page.goto("/settings/brands");
  await expect(page).toHaveTitle("Brand settings · RelayX");
  await assertNoHorizontalScroll("/settings/brands");

  await page.goto("/conversations/demo-conversation-1042");
  await expect(page).toHaveTitle("Conversation workspace · RelayX");
  await assertNoHorizontalScroll("/conversations/demo-conversation-1042");

  await page.goto("/chat");
  await expect(page).toHaveTitle("Delivery support chat · RelayX");
  await assertNoHorizontalScroll("/chat");

  await page.goto("/");
  await expect(page).toHaveTitle(/RelayX/);
  await assertNoHorizontalScroll("/");
});

test("every page has its own server title and a matching branded share preview", async ({ page }) => {
  const routes = [
    {
      path: "/",
      title: "Delivery recovery overview · RelayX",
      socialTitle: "RelayX — Delivery recovery overview",
      imageAlt: "RelayX delivery recovery workspace preview",
    },
    {
      path: "/dashboard",
      title: "Operations overview · RelayX",
      socialTitle: "RelayX — Operations overview",
      imageAlt: "RelayX operations overview page preview",
    },
    {
      path: "/queue",
      title: "Client conversations · RelayX",
      socialTitle: "RelayX — Client conversations",
      imageAlt: "RelayX client conversation directory preview",
    },
    {
      path: "/conversations/demo-conversation-1042",
      title: "Conversation workspace · RelayX",
      socialTitle: "RelayX — Conversation workspace",
      imageAlt: "RelayX conversation workspace page preview",
    },
    {
      path: "/settings/brands",
      title: "Brand settings · RelayX",
      socialTitle: "RelayX — Brand settings",
      imageAlt: "RelayX brand settings page preview",
    },
    {
      path: "/chat",
      title: "Delivery support chat · RelayX",
      socialTitle: "RelayX — Delivery support chat",
      imageAlt: "RelayX delivery support chat page preview",
    },
  ];

  for (const route of routes) {
    await page.goto(route.path);
    await expect(page).toHaveTitle(route.title);
    await expect(page.locator('meta[property="og:title"]')).toHaveAttribute("content", route.socialTitle);
    await expect(page.locator('meta[property="og:image"]')).toHaveCount(1);
    await expect(page.locator('meta[property="og:image:alt"]')).toHaveAttribute("content", route.imageAlt);
  }
});


test("operator credential remains unverified until a protected API response succeeds", async ({ page }) => {
  const requestCount = await mockOperatorMetrics(page, {
    status: 200,
    body: {
      total_conversations: 0,
      contacted: 0,
      resolved: 0,
      rescued: 0,
      median_time_to_resolve_seconds: null,
      cost_per_rescued_inr: null,
      request_id: "pw-metrics",
    },
  });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Connect session" }).click();
  await page.getByLabel("Externally issued operator Bearer token").fill("synthetic-playwright-token");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect.poll(requestCount).toBe(1);
  await expect(page.getByTestId("operator-access-status")).toContainText("Backend access verified");
});

test("401 rejects the credential without switching to synthetic client fixtures", async ({ page }) => {
  const requestCount = await mockOperatorMetrics(page, {
    status: 401,
    body: { error: { code: "OPERATOR_SESSION_EXPIRED", message: "Expired", retryable: false, request_id: "pw-401" } },
  });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Connect session" }).click();
  await page.getByLabel("Externally issued operator Bearer token").fill("expired-playwright-token");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect.poll(requestCount).toBe(1);
  await expect(page.getByTestId("operator-access-status")).toContainText("Credential rejected");
  await expect(page.getByRole("button", { name: "Return to preview" })).toBeVisible();
  await expect(page.getByText("Synthetic cases in preview", { exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "Clients" }).click();
  await expect(page.getByText("Could not load client conversations.")).toBeVisible();
  await expect(page.getByText("SAMPLE CLIENT CONVERSATION")).toHaveCount(0);
});

test("403 remains a permission-denied live state", async ({ page }) => {
  const requestCount = await mockOperatorMetrics(page, {
    status: 403,
    body: { error: { code: "PERMISSION_DENIED", message: "Forbidden", retryable: false, request_id: "pw-403" } },
  });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Connect session" }).click();
  await page.getByLabel("Externally issued operator Bearer token").fill("permission-limited-token");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect.poll(requestCount).toBe(1);
  await expect(page.getByTestId("operator-access-status")).toContainText("Permission denied");
  await expect(page.getByRole("button", { name: "Return to preview" })).toBeVisible();
  await expect(page.getByText("Synthetic cases in preview", { exact: true })).toHaveCount(0);
});

test("operator API network failure is unavailable, not authenticated or synthetic", async ({ page }) => {
  const requestCount = await mockOperatorMetrics(page, { status: 0, abort: true });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Connect session" }).click();
  await page.getByLabel("Externally issued operator Bearer token").fill("network-token");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect.poll(requestCount).toBe(1);
  await expect(page.getByTestId("operator-access-status")).toContainText("Verification unavailable");
  await expect(page.getByRole("button", { name: "Return to preview" })).toBeVisible();
  await expect(page.getByText("Synthetic cases in preview", { exact: true })).toHaveCount(0);
});
