(function () {
  let data = window.REPORT_DATA;

  if (!data) {
    document.body.innerHTML =
      "<main style='padding:24px;font-family:Microsoft YaHei,sans-serif;'>未找到报告数据，请先重新生成 report-data.js。</main>";
    return;
  }

  const state = {
    filter: "all",
    selectedId: data.topMatches[0] ? data.topMatches[0].promoterId : null,
    serviceReady: false,
    activeTaskId: "",
    pollTimer: null,
  };

  const isHttpMode = /^https?:$/i.test(window.location.protocol);

  const formatNumber = (value) => {
    if (typeof value !== "number") {
      return value;
    }
    return new Intl.NumberFormat("zh-CN").format(value);
  };

  const escapeHtml = (value) =>
    String(value || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");

  const getMetric = (key) => data.buyerProfile.coreMetrics[key];
  const getCrowd = (key) => data.buyerProfile.crowdProfile[key] || {};

  const firstSentence = (text) => {
    const clean = String(text || "").trim();
    const cut = clean.match(/^.*?[。！？]/);
    return cut ? cut[0] : clean;
  };

  const create = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  };

  const appendPills = (container, items) => {
    items.forEach((item) => {
      container.appendChild(create("span", "meta-pill", item));
    });
  };

  const parseIdsFromText = (text) => {
    let normalized = String(text || "");
    ["\r", "\t", ",", "，", ";", "；", " "].forEach((separator) => {
      normalized = normalized.replaceAll(separator, "\n");
    });
    const result = [];
    const seen = new Set();
    normalized.split("\n").forEach((part) => {
      const value = part.trim();
      if (!value || seen.has(value)) {
        return;
      }
      seen.add(value);
      result.push(value);
    });
    return result;
  };

  const getElements = () => ({
    modeBadge: document.getElementById("query-mode-badge"),
    singleIdInput: document.getElementById("single-id-input"),
    batchIdsInput: document.getElementById("batch-ids-input"),
    ignoreValidInput: document.getElementById("ignore-valid-input"),
    fileInput: document.getElementById("batch-file-input"),
    importFileBtn: document.getElementById("import-file-btn"),
    useCurrentIdsBtn: document.getElementById("use-current-ids-btn"),
    runQueryBtn: document.getElementById("run-query-btn"),
    queryStatus: document.getElementById("query-status"),
  });

  function setData(nextData) {
    data = nextData;
    window.REPORT_DATA = nextData;
    state.filter = "all";
    state.selectedId = nextData.topMatches[0] ? nextData.topMatches[0].promoterId : null;
    document.querySelectorAll(".filter-btn").forEach((button) => {
      button.classList.toggle("active", button.dataset.filter === "all");
    });
    renderAll();
  }

  function renderHero() {
    document.getElementById("report-title").textContent = data.reportTitle;
    document.getElementById("hero-summary").textContent = firstSentence(data.analysis.buyerSummary);

    const heroMeta = document.getElementById("hero-meta");
    heroMeta.innerHTML = "";
    appendPills(heroMeta, [
      `统计周期 ${data.buyerProfile.statRange}`,
      `页面更新 ${data.buyerProfile.pageUpdatedAt}`,
      `分析模型 ${data.analysis.model}`,
      `分析时间 ${data.analysis.analyzedAt}`,
    ]);

    const best = data.topMatches[0];
    const highlight = document.getElementById("hero-highlight");
    if (!best) {
      highlight.innerHTML = "<p class='detail-empty'>当前没有可展示的达人结果。</p>";
      return;
    }

    highlight.innerHTML = "";
    highlight.appendChild(create("span", "highlight-label", "当前最值得先测"));
    highlight.appendChild(create("h2", "highlight-title", best.name));
    highlight.appendChild(create("p", "highlight-sub", best.reason));

    const score = create("div", "highlight-score");
    score.appendChild(create("span", "score-number", String(best.matchScore)));
    score.appendChild(create("span", "score-suffix", `分 · ${best.tier}级推荐`));
    highlight.appendChild(score);

    const meta = create("div", "chip-wrap");
    [
      `ID ${best.promoterId}`,
      `粉丝 ${best.overview.fans || "-"}`,
      `短视频销售额 ${best.overview.shortVideoSales || "-"}`,
      `食品样本 ${best.foodCount || "-"}`,
    ].forEach((item) => {
      meta.appendChild(create("span", "chip", item));
    });
    highlight.appendChild(meta);
  }

  function renderMetrics() {
    const grid = document.getElementById("metric-grid");
    const cards = [
      {
        label: "成交用户数",
        value: formatNumber(getMetric("成交用户数")),
        note: "这轮画像的真实成交基数。",
        tone: "",
      },
      {
        label: "首购用户数",
        value: formatNumber(getMetric("首购用户数")),
        note: "新客驱动非常明显，适合低门槛起量。",
        tone: "",
      },
      {
        label: "客单价",
        value: `¥${getMetric("客单价")}`,
        note: "核心带集中在 8.9 / 13.9 / 19.31。",
        tone: "accent",
      },
      {
        label: "短视频引导成交",
        value: formatNumber(getMetric("带货短视频引导成交用户数")),
        note: "这轮要优先看短视频承接能力。",
        tone: "accent",
      },
      {
        label: "直播间引导成交",
        value: formatNumber(getMetric("直播间引导成交用户数")),
        note: "直播更适合承接验证，不是主要起量源。",
        tone: "",
      },
      {
        label: "非粉丝占比",
        value: `${getCrowd("非粉丝占比")}%`,
        note: "商品得靠内容即时转化，不能只靠铁粉。",
        tone: "olive",
      },
    ];

    grid.innerHTML = "";
    cards.forEach((item) => {
      const card = create("article", `metric-card ${item.tone}`.trim());
      card.appendChild(create("div", "metric-label", item.label));
      card.appendChild(create("div", "metric-value", item.value));
      card.appendChild(create("div", "metric-note", item.note));
      grid.appendChild(card);
    });
  }

  function renderProfile() {
    const profileGrid = document.getElementById("profile-grid");
    const business = data.buyerProfile.businessContext;
    const gender = getCrowd("性别");
    const age = getCrowd("年龄");
    const province = getCrowd("省份");
    const active = getCrowd("买家活跃时间");

    const cards = [
      {
        title: "主力性别",
        main: `${gender.主导 || "-"} ${gender.占比 || "-"}%`,
        sub: "女性盘非常明显，话术和场景要更生活化。",
      },
      {
        title: "主力年龄",
        main: `${age.主导 || "-"} 岁`,
        sub: "31-40 岁是本轮最重要的验证人群。",
      },
      {
        title: "地域重心",
        main: province.主导 || "-",
        sub: "北方、华北、下沉市场信号最强。",
      },
      {
        title: "商品主题",
        main: business.product_theme || "-",
        sub: `偏好类目：${business.category_preference || "-"}`,
      },
      {
        title: "活跃时段",
        main: active.时段 || "-",
        sub: `活跃占比 ${active.占比 || "-"}%，适合晚间起量内容。`,
      },
      {
        title: "建议价格带",
        main: (business.price_band_hint || []).join(" / "),
        sub: "优先 8.9 引流、13.9 核心、19.9 组合款。",
      },
    ];

    profileGrid.innerHTML = "";
    cards.forEach((item) => {
      const card = create("article", "profile-card");
      card.appendChild(create("h3", "", item.title));
      card.appendChild(create("div", "profile-main", item.main));
      card.appendChild(create("div", "profile-sub", item.sub));
      profileGrid.appendChild(card);
    });

    const trafficCard = document.getElementById("traffic-card");
    const video = Number(getMetric("带货短视频引导成交用户数")) || 0;
    const live = Number(getMetric("直播间引导成交用户数")) || 0;
    const total = video + live || 1;
    const videoPercent = ((video / total) * 100).toFixed(1);
    const livePercent = ((live / total) * 100).toFixed(1);

    trafficCard.innerHTML = `
      <div class="section-head section-head-tight">
        <div>
          <h2 style="font-size:24px;">成交来源</h2>
          <p>短视频明显强于直播间，是这轮筛选的关键条件。</p>
        </div>
      </div>
      <div class="traffic-bars">
        <div class="traffic-row">
          <span>短视频</span>
          <div class="traffic-track"><div class="traffic-fill video" style="width:${videoPercent}%"></div></div>
          <strong>${videoPercent}%</strong>
        </div>
        <div class="traffic-row">
          <span>直播间</span>
          <div class="traffic-track"><div class="traffic-fill live" style="width:${livePercent}%"></div></div>
          <strong>${livePercent}%</strong>
        </div>
      </div>
    `;

    document.getElementById("strategy-copy").textContent = data.analysis.strategy;

    const cityChips = document.getElementById("city-chips");
    cityChips.innerHTML = "";
    data.buyerProfile.topCities.forEach((city) => {
      cityChips.appendChild(create("span", "chip", `${city.city} ${city.rate}%`));
    });
    document.getElementById("city-note").textContent = `${data.buyerProfile.topCities.length} 个重点城市`;
  }

  function getVisibleMatches() {
    if (state.filter === "all") {
      return data.topMatches;
    }
    return data.topMatches.filter((item) => item.tier === state.filter);
  }

  function renderRanking() {
    const list = document.getElementById("ranking-list");
    const matches = getVisibleMatches();

    if (!matches.some((item) => item.promoterId === state.selectedId)) {
      state.selectedId = matches[0] ? matches[0].promoterId : null;
    }

    list.innerHTML = "";
    matches.forEach((item, index) => {
      const card = create(
        "article",
        `rank-card${item.promoterId === state.selectedId ? " active" : ""}`
      );
      card.dataset.id = item.promoterId;
      card.innerHTML = `
        <div class="rank-top">
          <div>
            <div class="metric-label">TOP ${index + 1}</div>
            <h3 class="rank-name">${item.name}</h3>
            <div class="rank-id">ID ${item.promoterId}</div>
          </div>
          <div class="tier-badge ${item.tier.toLowerCase()}">${item.tier} · ${item.matchScore}</div>
        </div>
        <div class="rank-stats">
          <div class="mini-stat">
            <div class="mini-label">粉丝</div>
            <div class="mini-value">${item.overview.fans || "-"}</div>
          </div>
          <div class="mini-stat">
            <div class="mini-label">分销销售额</div>
            <div class="mini-value">${item.overview.distributionSales || "-"}</div>
          </div>
          <div class="mini-stat">
            <div class="mini-label">短视频销售额</div>
            <div class="mini-value">${item.overview.shortVideoSales || "-"}</div>
          </div>
          <div class="mini-stat">
            <div class="mini-label">食品样本</div>
            <div class="mini-value">${item.foodCount || "-"}</div>
          </div>
        </div>
        <div class="rank-copy">${firstSentence(item.reason)}</div>
      `;
      card.addEventListener("click", function () {
        state.selectedId = item.promoterId;
        renderRanking();
        renderDetail();
      });
      list.appendChild(card);
    });

    if (matches.length === 0) {
      list.innerHTML = "<div class='detail-empty'>当前筛选条件下没有达人。</div>";
    }
  }

  function renderDetail() {
    const panel = document.getElementById("detail-panel");
    const item = data.topMatches.find((entry) => entry.promoterId === state.selectedId);

    if (!item) {
      panel.innerHTML = "<div class='detail-empty'>选择一个达人后，这里会显示更细的合作信息。</div>";
      return;
    }

    const audienceChips = item.audience
      .map((group) => {
        return `
          <div>
            <strong>${group.title}</strong>
            <div class="chip-wrap">
              ${group.labels.map((label) => `<span class="mini-chip">${escapeHtml(label)}</span>`).join("")}
            </div>
          </div>
        `;
      })
      .join("");

    const categoryChips = item.categories
      .map((entry) => `<span class="mini-chip">${escapeHtml(entry.name)} · ${escapeHtml(entry.sales || "-")} · ${escapeHtml(entry.avgPrice || "-")}</span>`)
      .join("");

    const foodList = item.foodItems
      .map(
        (food) => `
          <article class="food-item">
            <div class="food-title">${escapeHtml(food.title)}</div>
            <div class="food-meta">
              <span class="mini-chip">价格 ${escapeHtml(food.price || "-")}</span>
              <span class="mini-chip">销量 ${escapeHtml(food.sale || "-")}</span>
              <span class="mini-chip">短视频 ${escapeHtml(food.shortVideoCount || "0")}</span>
              <span class="mini-chip">直播 ${escapeHtml(food.liveStreamCount || "0")}</span>
            </div>
          </article>
        `
      )
      .join("");

    panel.innerHTML = `
      <div class="detail-header">
        <div>
          <div class="metric-label">推荐细节</div>
          <h3 class="detail-name">${escapeHtml(item.name)}</h3>
          <div class="detail-id">ID ${escapeHtml(item.promoterId)} · 数据更新 ${escapeHtml(item.updatedAt || "-")}</div>
        </div>
        <div class="detail-score">
          <div class="detail-score-number">${escapeHtml(item.matchScore)}</div>
          <div class="tier-badge ${String(item.tier || "").toLowerCase()}">${escapeHtml(item.tier)}级</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>为什么适合</h3>
        <div class="detail-copy">${escapeHtml(item.reason)}</div>
      </div>

      <div class="detail-section">
        <h3>风险提示</h3>
        <div class="detail-copy risk-copy">${escapeHtml(item.risk)}</div>
      </div>

      <div class="detail-section">
        <h3>基础盘面</h3>
        <div class="detail-grid">
          <div class="detail-stat">
            <div class="detail-stat-label">粉丝数</div>
            <div class="detail-stat-value">${escapeHtml(item.overview.fans || "-")}</div>
          </div>
          <div class="detail-stat">
            <div class="detail-stat-label">分销销售额</div>
            <div class="detail-stat-value">${escapeHtml(item.overview.distributionSales || "-")}</div>
          </div>
          <div class="detail-stat">
            <div class="detail-stat-label">带货视频数量</div>
            <div class="detail-stat-value">${escapeHtml(item.overview.videoCount || "-")}</div>
          </div>
          <div class="detail-stat">
            <div class="detail-stat-label">带货短视频销售额</div>
            <div class="detail-stat-value">${escapeHtml(item.overview.shortVideoSales || "-")}</div>
          </div>
          <div class="detail-stat">
            <div class="detail-stat-label">推广商品数</div>
            <div class="detail-stat-value">${escapeHtml(item.overview.promotedProducts || "-")}</div>
          </div>
          <div class="detail-stat">
            <div class="detail-stat-label">合作店铺数</div>
            <div class="detail-stat-value">${escapeHtml(item.overview.shops || "-")}</div>
          </div>
        </div>
      </div>

      <div class="detail-section">
        <h3>类目与人群标签</h3>
        <div class="chip-wrap">${categoryChips}</div>
        <div class="detail-copy" style="margin-top:14px;">${audienceChips}</div>
      </div>

      <div class="detail-section">
        <h3>食品带货样本</h3>
        <div class="food-list">${foodList || "<div class='detail-empty'>当前没有可展示的食品样本。</div>"}</div>
      </div>
    `;
  }

  function renderLowPriority() {
    const wrap = document.getElementById("low-priority-list");
    wrap.innerHTML = "";

    data.lowPriority.forEach((item) => {
      const card = create("article", "low-card");
      const audience = item.audience
        .slice(0, 3)
        .map((group) => group.labels[0])
        .filter(Boolean)
        .join(" · ");

      card.innerHTML = `
        <div class="low-card-header">
          <div>
            <div class="metric-label">低优先</div>
            <h3>${escapeHtml(item.name)}</h3>
            <div class="rank-id">ID ${escapeHtml(item.promoterId)}</div>
          </div>
          <div class="mini-chip">粉丝 ${escapeHtml(item.overview.fans || "-")}</div>
        </div>
        <p>${escapeHtml(item.reason)}</p>
        <div class="chip-wrap">
          <span class="mini-chip">${escapeHtml(audience || "画像信息有限")}</span>
        </div>
      `;
      wrap.appendChild(card);
    });
  }

  function bindFilters() {
    document.querySelectorAll(".filter-btn").forEach((button) => {
      button.addEventListener("click", function () {
        document.querySelectorAll(".filter-btn").forEach((node) => node.classList.remove("active"));
        button.classList.add("active");
        state.filter = button.dataset.filter;
        renderRanking();
        renderDetail();
      });
    });
  }

  function setQueryControlsEnabled(enabled) {
    const { singleIdInput, batchIdsInput, ignoreValidInput, importFileBtn, useCurrentIdsBtn, runQueryBtn } = getElements();
    [singleIdInput, batchIdsInput, ignoreValidInput, importFileBtn, useCurrentIdsBtn, runQueryBtn].forEach((node) => {
      if (!node) {
        return;
      }
      node.disabled = !enabled;
    });
  }

  function renderQueryStatus(message, tone, task) {
    const { queryStatus } = getElements();
    if (!queryStatus) {
      return;
    }

    const className = tone ? `query-status ${tone}` : "query-status";
    queryStatus.className = className;

    if (!message) {
      queryStatus.innerHTML = "";
      return;
    }

    const lines = [`<div class="query-status-title">${escapeHtml(message)}</div>`];
    if (task && task.stage) {
      lines.push(`<div class="query-status-meta">当前阶段：${escapeHtml(task.stage)}</div>`);
    }
    if (task && Array.isArray(task.submittedIds)) {
      lines.push(`<div class="query-status-meta">本次提交 ${task.submittedIds.length} 个 ID</div>`);
    }
    if (task && task.result && task.result.resolvedPromoterIds) {
      lines.push(
        `<div class="query-status-meta">有效达人 ${task.result.resolvedPromoterIds.length} 个：${escapeHtml(
          task.result.resolvedPromoterIds.join("、")
        )}</div>`
      );
    }
    if (task && task.result && task.result.output) {
      const output = task.result.output;
      if (output.json) {
        lines.push(`<div class="query-status-meta">结果 JSON：${escapeHtml(output.json)}</div>`);
      }
      if (output.markdown) {
        lines.push(`<div class="query-status-meta">结果 Markdown：${escapeHtml(output.markdown)}</div>`);
      }
    }
    if (task && task.error) {
      lines.push(`<pre class="query-error">${escapeHtml(task.error)}</pre>`);
    }

    queryStatus.innerHTML = lines.join("");
  }

  async function pollTask(taskId) {
    clearInterval(state.pollTimer);

    const tick = async () => {
      try {
        const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}`, {
          cache: "no-store",
        });
        const payload = await response.json();
        if (!payload.ok) {
          throw new Error(payload.error || "任务状态获取失败");
        }

        const task = payload.task;
        if (task.status === "completed") {
          clearInterval(state.pollTimer);
          state.activeTaskId = "";
          setQueryControlsEnabled(true);
          renderQueryStatus("查询完成，页面已更新为本次分析结果。", "success", task);
          if (task.result && task.result.reportData) {
            setData(task.result.reportData);
          }
          return;
        }

        if (task.status === "error") {
          clearInterval(state.pollTimer);
          state.activeTaskId = "";
          setQueryControlsEnabled(true);
          renderQueryStatus("查询失败，请看下面的错误信息。", "error", task);
          return;
        }

        renderQueryStatus("任务执行中，请稍等。抓取时会打开浏览器页面。", "running", task);
      } catch (error) {
        clearInterval(state.pollTimer);
        state.activeTaskId = "";
        setQueryControlsEnabled(true);
        renderQueryStatus(`轮询任务状态失败：${error.message}`, "error");
      }
    };

    await tick();
    state.pollTimer = window.setInterval(tick, 2000);
  }

  async function submitQuery() {
    const { singleIdInput, batchIdsInput, ignoreValidInput } = getElements();
    const ids = parseIdsFromText(`${singleIdInput.value}\n${batchIdsInput.value}`);
    if (ids.length === 0) {
      renderQueryStatus("请先输入至少一个达人 ID。", "error");
      return;
    }

    try {
      setQueryControlsEnabled(false);
      renderQueryStatus("正在提交查询任务。", "running");

      const response = await fetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ids,
          ignoreValid: Boolean(ignoreValidInput.checked),
        }),
      });
      const payload = await response.json();
      if (!payload.ok) {
        throw new Error(payload.error || "提交任务失败");
      }

      state.activeTaskId = payload.task.taskId;
      renderQueryStatus("任务已创建，开始执行。", "running", payload.task);
      await pollTask(payload.task.taskId);
    } catch (error) {
      setQueryControlsEnabled(true);
      renderQueryStatus(`提交失败：${error.message}`, "error");
    }
  }

  async function initializeQueryPanel() {
    const {
      modeBadge,
      fileInput,
      importFileBtn,
      useCurrentIdsBtn,
      runQueryBtn,
      batchIdsInput,
      queryStatus,
    } = getElements();

    if (!queryStatus) {
      return;
    }

    if (!isHttpMode) {
      modeBadge.textContent = "静态模式";
      modeBadge.classList.add("offline");
      setQueryControlsEnabled(false);
      renderQueryStatus("当前是直接打开的静态页面。想要输入 ID 查询，请用本地服务方式打开。", "info");
      return;
    }

    try {
      const response = await fetch("/api/health", { cache: "no-store" });
      const payload = await response.json();
      if (!payload.ok) {
        throw new Error(payload.error || "服务连接失败");
      }
      state.serviceReady = true;
      modeBadge.textContent = "本地服务已连接";
      modeBadge.classList.add("online");
      setQueryControlsEnabled(true);
      renderQueryStatus("服务已就绪。输入 ID 后点击“开始查询”。抓取过程中会自动打开快手浏览器页。", "info");
    } catch (error) {
      modeBadge.textContent = "服务不可用";
      modeBadge.classList.add("offline");
      setQueryControlsEnabled(false);
      renderQueryStatus(`无法连接本地服务：${error.message}`, "error");
      return;
    }

    importFileBtn.addEventListener("click", function () {
      fileInput.click();
    });

    fileInput.addEventListener("change", function () {
      const file = fileInput.files && fileInput.files[0];
      if (!file) {
        return;
      }
      const reader = new FileReader();
      reader.onload = function () {
        const currentIds = parseIdsFromText(batchIdsInput.value);
        const importedIds = parseIdsFromText(reader.result);
        const merged = Array.from(new Set(currentIds.concat(importedIds)));
        batchIdsInput.value = merged.join("\n");
        renderQueryStatus(`已导入 ${importedIds.length} 个 ID。`, "info");
      };
      reader.onerror = function () {
        renderQueryStatus("文件读取失败，请换一个 txt/csv 文件重试。", "error");
      };
      reader.readAsText(file, "utf-8");
      fileInput.value = "";
    });

    useCurrentIdsBtn.addEventListener("click", function () {
      batchIdsInput.value = data.topMatches.map((item) => item.promoterId).join("\n");
      renderQueryStatus(`已填入当前榜单 ${data.topMatches.length} 个达人 ID。`, "info");
    });

    runQueryBtn.addEventListener("click", function () {
      submitQuery();
    });
  }

  function renderAll() {
    renderHero();
    renderMetrics();
    renderProfile();
    renderRanking();
    renderDetail();
    renderLowPriority();
  }

  renderAll();
  bindFilters();
  initializeQueryPanel();
})();
