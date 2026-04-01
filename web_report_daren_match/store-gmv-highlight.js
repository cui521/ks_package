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

  function getStoreGmv(item) {
    return item?.storeGmv || {};
  }

  function getQueryStats(item) {
    return item?.queryStats || {};
  }

  function getQueryCount3m(item) {
    const value = Number(getQueryStats(item).queryCount3m);
    return Number.isFinite(value) && value > 0 ? value : 0;
  }

  function formatQueryCount(item) {
    return `近3个月查询 ${getQueryCount3m(item)} 次`;
  }

  function hasStoreGmv(item) {
    return Boolean(getStoreGmv(item).hasSales);
  }

  function formatStoreGmv(value) {
    const text = String(value || "").trim();
    if (!text || text === "0" || text === "0.00") {
      return "-";
    }
    return text.startsWith("¥") ? text : `¥${text}`;
  }

  function findTopMatchById(report, promoterId) {
    return (report.topMatches || []).find((item) => item.promoterId === promoterId) || null;
  }

  function ensureBadgeStack(topNode) {
    if (!topNode) {
      return null;
    }
    let stack = topNode.querySelector(".rank-badge-stack");
    if (stack) {
      return stack;
    }
    const badge = topNode.querySelector(".tier-badge");
    if (!badge) {
      return null;
    }
    stack = document.createElement("div");
    stack.className = "rank-badge-stack";
    badge.replaceWith(stack);
    stack.appendChild(badge);
    return stack;
  }

  function enhanceHero(report) {
    const best = (report.topMatches || [])[0];
    const heroHighlight = document.getElementById("hero-highlight");
    const chipWrap = heroHighlight?.querySelector(".chip-wrap");
    const scoreWrap = heroHighlight?.querySelector(".highlight-score");
    if (!heroHighlight || !chipWrap || !scoreWrap) {
      return;
    }

    heroHighlight.classList.toggle("has-store-gmv", hasStoreGmv(best));
    chipWrap.querySelectorAll(".store-gmv-pill").forEach((node) => node.remove());
    scoreWrap.querySelectorAll(".query-count-badge").forEach((node) => node.remove());

    if (best) {
      const badge = document.createElement("span");
      badge.className = "query-count-badge hero-query-count";
      badge.textContent = formatQueryCount(best);
      scoreWrap.prepend(badge);
    }

    if (!hasStoreGmv(best)) {
      return;
    }

    const pill = document.createElement("span");
    pill.className = "chip chip-strong store-gmv-pill";
    pill.textContent = `本店历史GMV ${formatStoreGmv(getStoreGmv(best).historyTotal)}`;
    chipWrap.appendChild(pill);
  }

  function enhanceRanking(report) {
    document.querySelectorAll("#ranking-list .rank-card").forEach((card) => {
      const promoterId = card.dataset.id;
      const item = findTopMatchById(report, promoterId);
      const statsWrap = card.querySelector(".rank-stats");
      const badgeStack = ensureBadgeStack(card.querySelector(".rank-top"));

      card.classList.toggle("has-store-gmv", hasStoreGmv(item));
      badgeStack?.querySelectorAll(".query-count-badge").forEach((node) => node.remove());
      badgeStack?.querySelectorAll(".store-gmv-badge").forEach((node) => node.remove());
      statsWrap?.querySelectorAll(".store-gmv-stat").forEach((node) => node.remove());

      if (item && badgeStack) {
        const badge = document.createElement("div");
        badge.className = "query-count-badge ranking-query-count";
        badge.textContent = formatQueryCount(item);
        const tierBadge = badgeStack.querySelector(".tier-badge");
        if (tierBadge) {
          tierBadge.before(badge);
        } else {
          badgeStack.appendChild(badge);
        }
      }

      if (!hasStoreGmv(item)) {
        return;
      }

      const badge = document.createElement("div");
      badge.className = "store-gmv-badge";
      badge.textContent = "本店有GMV";
      badgeStack?.prepend(badge);

      if (statsWrap) {
        const stat = document.createElement("div");
        stat.className = "mini-stat highlight store-gmv-stat";
        stat.innerHTML = `
          <div class="mini-label">本店历史GMV</div>
          <div class="mini-value">${escapeHtml(formatStoreGmv(getStoreGmv(item).historyTotal))}</div>
        `;
        statsWrap.appendChild(stat);
      }
    });
  }

  function enhanceDetail(report) {
    const detailPanel = document.getElementById("detail-panel");
    if (!detailPanel) {
      return;
    }

    const activeId =
      document.querySelector("#ranking-list .rank-card.active")?.dataset.id ||
      document.querySelector("#ranking-list .rank-card")?.dataset.id;
    const item = activeId ? findTopMatchById(report, activeId) : null;
    const detailGrid = detailPanel.querySelector(".detail-grid");
    const detailScore = detailPanel.querySelector(".detail-score");

    detailPanel.querySelectorAll(".detail-banner.store-gmv-banner").forEach((node) => node.remove());
    detailGrid?.querySelectorAll(".store-gmv-detail-stat").forEach((node) => node.remove());
    detailScore?.querySelectorAll(".query-count-badge").forEach((node) => node.remove());

    if (item && detailScore) {
      const badge = document.createElement("div");
      badge.className = "query-count-badge detail-query-count";
      badge.textContent = formatQueryCount(item);
      detailScore.prepend(badge);
    }

    if (!item || !detailGrid || !hasStoreGmv(item)) {
      return;
    }

    const banner = document.createElement("div");
    banner.className = "detail-banner store-gmv-banner";
    banner.innerHTML = `
      该达人在本店已有成交沉淀：近3个月 GMV ${escapeHtml(formatStoreGmv(getStoreGmv(item).recent3m))}，
      历史总 GMV ${escapeHtml(formatStoreGmv(getStoreGmv(item).historyTotal))}。
    `;

    const firstSection = detailPanel.querySelector(".detail-section");
    if (firstSection) {
      firstSection.before(banner);
    }

    const recentStat = document.createElement("div");
    recentStat.className = "detail-stat highlight store-gmv-detail-stat";
    recentStat.innerHTML = `
      <div class="detail-stat-label">本店近3个月GMV</div>
      <div class="detail-stat-value">${escapeHtml(formatStoreGmv(getStoreGmv(item).recent3m))}</div>
    `;

    const historyStat = document.createElement("div");
    historyStat.className = "detail-stat highlight store-gmv-detail-stat";
    historyStat.innerHTML = `
      <div class="detail-stat-label">本店历史总GMV</div>
      <div class="detail-stat-value">${escapeHtml(formatStoreGmv(getStoreGmv(item).historyTotal))}</div>
    `;

    detailGrid.appendChild(recentStat);
    detailGrid.appendChild(historyStat);
  }

  function enhanceLowPriority(report) {
    const cards = document.querySelectorAll("#low-priority-list .low-card");
    cards.forEach((card, index) => {
      const item = (report.lowPriority || [])[index];
      const chipWrap = card.querySelector(".chip-wrap");

      card.classList.toggle("has-store-gmv", hasStoreGmv(item));
      chipWrap?.querySelectorAll(".store-gmv-pill").forEach((node) => node.remove());

      if (!item || !chipWrap || !hasStoreGmv(item)) {
        return;
      }

      const pill = document.createElement("span");
      pill.className = "mini-chip chip-strong store-gmv-pill";
      pill.textContent = `本店历史GMV ${formatStoreGmv(getStoreGmv(item).historyTotal)}`;
      chipWrap.appendChild(pill);
    });
  }

  function applyStoreGmvEnhancements() {
    const report = getReport();
    if (!report) {
      return;
    }

    skipObserver = true;
    try {
      enhanceHero(report);
      enhanceRanking(report);
      enhanceDetail(report);
      enhanceLowPriority(report);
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
    timer = window.setTimeout(applyStoreGmvEnhancements, 40);
  }

  applyStoreGmvEnhancements();

  const observer = new MutationObserver(scheduleApply);
  observer.observe(document.body, { childList: true, subtree: true });
})();
