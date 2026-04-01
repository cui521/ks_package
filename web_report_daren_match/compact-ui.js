(function () {
  const escapeHtml = (value) =>
    String(value || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");

  let skipObserver = false;
  let timer = null;

  function getReport() {
    return window.REPORT_DATA || null;
  }

  function compactProfileSection(report) {
    const profileGrid = document.getElementById("profile-grid");
    const trafficCard = document.getElementById("traffic-card");
    const cityNote = document.getElementById("city-note");
    const cityChips = document.getElementById("city-chips");
    const cityCluster = cityChips ? cityChips.closest(".city-cluster") : null;

    if (!profileGrid || !trafficCard || !cityNote || !cityChips) {
      return;
    }

    const crowd = report.buyerProfile.crowdProfile || {};
    const business = report.buyerProfile.businessContext || {};
    const gender = crowd["性别"] || {};
    const age = crowd["年龄"] || {};
    const province = crowd["省份"] || {};
    const active = crowd["买家活跃时间"] || {};
    const metrics = report.buyerProfile.coreMetrics || {};

    const cards = [
      { title: "主力性别", main: `${gender["主导"] || "-"} ${gender["占比"] || "-"}%`, note: "女性盘明显" },
      { title: "主力年龄", main: `${age["主导"] || "-"} 岁`, note: "重点验证人群" },
      { title: "地域重心", main: `${province["主导"] || "-"} ${province["占比"] || "-"}%`, note: "偏北方下沉" },
      { title: "偏好类目", main: business.category_preference || "-", note: "零食/坚果/特产" },
      { title: "活跃时段", main: active["时段"] || "-", note: `活跃占比 ${active["占比"] || "-"}%` },
      { title: "建议价格带", main: (business.price_band_hint || []).join(" / "), note: "低客单快消" },
    ];

    profileGrid.classList.add("profile-grid-compact");
    profileGrid.innerHTML = cards
      .map(
        (item) => `
          <article class="profile-card compact-ui">
            <div class="profile-kicker">${escapeHtml(item.title)}</div>
            <div class="profile-main tight">${escapeHtml(item.main)}</div>
            <div class="profile-note">${escapeHtml(item.note)}</div>
          </article>
        `
      )
      .join("");

    const video = Number(metrics["带货短视频引导成交用户数"] || 0);
    const live = Number(metrics["直播间引导成交用户数"] || 0);
    const total = video + live || 1;
    const videoPercent = ((video / total) * 100).toFixed(1);
    const livePercent = ((live / total) * 100).toFixed(1);
    const pathRatio = live > 0 ? (video / live).toFixed(1) : "∞";

    trafficCard.classList.add("traffic-card-compact");
    trafficCard.innerHTML = `
      <div class="traffic-topline">
        <div>
          <div class="metric-label">成交路径快照</div>
          <div class="traffic-title">短视频承接更强</div>
        </div>
        <div class="traffic-ratio">${escapeHtml(pathRatio)}x</div>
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
      <div class="chip-wrap compact-chip-wrap">
        <span class="mini-chip">非粉丝 ${escapeHtml(crowd["非粉丝占比"])}%</span>
        <span class="mini-chip">成交用户 ${escapeHtml(metrics["成交用户数"])}</span>
        <span class="mini-chip">客单价 ¥${escapeHtml(metrics["客单价"])}</span>
      </div>
    `;

    const cities = report.buyerProfile.topCities || [];
    const primaryCities = cities.slice(0, 4);
    const moreCities = cities.slice(4);

    if (cityCluster) {
      cityCluster.classList.add("city-cluster-compact");
    }
    cityNote.textContent = `${cities.length} 个重点城市`;
    cityChips.innerHTML = primaryCities
      .map((city) => `<span class="chip">${escapeHtml(city.city)} ${escapeHtml(city.rate)}%</span>`)
      .join("");
    if (moreCities.length > 0) {
      cityChips.innerHTML += `
        <details class="chip-fold">
          <summary class="chip chip-more">+${moreCities.length} 更多</summary>
          <div class="chip-wrap chip-wrap-nested">
            ${moreCities
              .map((city) => `<span class="chip">${escapeHtml(city.city)} ${escapeHtml(city.rate)}%</span>`)
              .join("")}
          </div>
        </details>
      `;
    }
  }

  function compactStrategySection(report) {
    const strategyCopy = document.getElementById("strategy-copy");
    if (!strategyCopy) {
      return;
    }

    const topNames = (report.topMatches || [])
      .slice(0, 3)
      .map((item) => item.name)
      .filter(Boolean)
      .join(" / ");
    const prices = (report.buyerProfile.businessContext?.price_band_hint || []).join(" / ");
    const testCount = Math.min((report.topMatches || []).length || 1, 3);
    const cards = [
      {
        label: "投放节奏",
        title: `先做 ${testCount} 个达人并行小测`,
        copy: topNames ? `优先顺序：${topNames}` : "优先用当前高适配达人做小规模验证。",
      },
      {
        label: "SKU 结构",
        title: prices || "低客单三档组合",
        copy: "8.9 做引流，13.9 做主推，19.9/23.9 做组合利润款。",
      },
      {
        label: "内容方向",
        title: "特产认知 / 早餐代餐 / 解馋囤货",
        copy: "先用短视频测素材，再让直播或货架承接转化。",
      },
      {
        label: "核验重点",
        title: "点击率 / 挂车成交 / 退款率",
        copy: "同时看讲解时长和组合装接受度，不急着放大预算。",
      },
    ];

    strategyCopy.classList.add("strategy-copy-compact");
    strategyCopy.innerHTML = `
      <div class="strategy-compact-grid">
        ${cards
          .map(
            (item) => `
              <article class="strategy-compact-card">
                <div class="strategy-card-label">${escapeHtml(item.label)}</div>
                <div class="strategy-card-title">${escapeHtml(item.title)}</div>
                <div class="strategy-card-copy">${escapeHtml(item.copy)}</div>
              </article>
            `
          )
          .join("")}
      </div>
      <details class="fold-card strategy-fold">
        <summary>查看完整执行建议</summary>
        <div class="strategy-full">${escapeHtml(report.analysis?.strategy || "")}</div>
      </details>
    `;
  }

  function applyCompactLayout() {
    const report = getReport();
    if (!report) {
      return;
    }

    skipObserver = true;
    try {
      compactProfileSection(report);
      compactStrategySection(report);
    } finally {
      window.setTimeout(function () {
        skipObserver = false;
      }, 0);
    }
  }

  function scheduleApply() {
    if (skipObserver) {
      return;
    }
    window.clearTimeout(timer);
    timer = window.setTimeout(applyCompactLayout, 40);
  }

  applyCompactLayout();

  const observer = new MutationObserver(scheduleApply);
  observer.observe(document.body, { childList: true, subtree: true });
})();
