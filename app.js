"use strict";

const SVG_NS = "http://www.w3.org/2000/svg";

const MATCH_LABELS = {
  M1: "M1 勝部首輪",
  M2: "M2 勝部首輪",
  M3: "M3 勝部決賽",
  M4: "M4 敗部首輪",
  M5: "M5 敗部決賽",
  M6: "M6 總決賽",
};

const DISPLAY_NAMES = {
  opus: "Claude",
  grok: "Grok",
  sol: "ChatGPT",
  neon: "Gemini",
};

const PLACE_LABELS = {
  "1st": "冠軍",
  "2nd": "第 2 名",
  "3rd": "第 3 名",
  "4th": "第 4 名",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function svgUse(symbolId, width, height, className, ariaLabel) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("width", String(width));
  svg.setAttribute("height", String(height));
  if (className) svg.setAttribute("class", className);
  if (ariaLabel) {
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", ariaLabel);
  } else {
    svg.setAttribute("aria-hidden", "true");
  }
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#${symbolId}`);
  svg.append(use);
  return svg;
}

function playerBadge(pid, iconSize) {
  const size = iconSize || 18;
  const wrap = el("span", "player-badge");
  wrap.append(
    svgUse(`logo-${pid}`, size, size, `brand-svg brand-${pid}`),
    el("span", "", DISPLAY_NAMES[pid] || pid)
  );
  return wrap;
}

function heartsEl(count, maxHearts, size) {
  const max = maxHearts || 3;
  const s = size || 16;
  const wrap = el("span", "hearts-row");
  wrap.setAttribute("role", "img");
  wrap.setAttribute("aria-label", `剩餘 ${count} 顆心`);
  for (let i = 0; i < max; i += 1) {
    wrap.append(svgUse(i < count ? "heart-full" : "heart-empty", s, s, "heart-svg"));
  }
  return wrap;
}

function dieUnitEl(val, size) {
  const s = size || 40;
  const unit = el("span", "die-unit");
  const label = val === 1 ? "1 點（萬用）" : `${val} 點`;
  unit.append(svgUse(`die-${val}`, s, s, "die-svg", label));
  if (val === 1) {
    unit.append(el("span", "die-wild-tag", "萬用"));
  }
  return unit;
}

function countMatchingFace(dice, targetFace) {
  let n = 0;
  for (const d of dice) {
    if (d === 1 || d === targetFace) n += 1;
  }
  return n;
}

function miniDiceStripEl(dice, targetFace, labelPrefix, size) {
  const s = size || 24;
  const matchCount = countMatchingFace(dice, targetFace);
  const strip = el("div", "mini-dice-row");
  strip.setAttribute("role", "img");
  strip.setAttribute(
    "aria-label",
    `${labelPrefix || "手牌"} ${dice.join("、")}，算 ${targetFace} 點的有 ${matchCount} 顆`
  );
  for (const d of dice) {
    const isHit = d === 1 || d === targetFace;
    const cls = isHit ? "mini-die mini-die-hit" : "mini-die mini-die-dim";
    strip.append(svgUse(`die-${d}`, s, s, cls));
  }
  return strip;
}

function scrollToEl(target) {
  if (!target) return;
  const reduced =
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  target.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
}

function parseHashRoute() {
  const m = /^#(m[1-6])(?:-r(\d+))?$/i.exec(window.location.hash.trim());
  if (!m) return null;
  return {
    matchId: m[1].toUpperCase(),
    roundNum: m[2] ? Number(m[2]) : 1,
  };
}

function computeStaticPlus3Pct() {
  // Exact binomial P(X >= 3) for 5 unseen dice with p = 1/3 (face + wild 1)
  let p = 0;
  const comb = [1, 5, 10, 10, 5, 1];
  for (let k = 3; k <= 5; k += 1) {
    p += comb[k] * Math.pow(1 / 3, k) * Math.pow(2 / 3, 5 - k);
  }
  return Math.round(p * 100);
}

async function init() {
  const resp = await fetch("./data.json", { cache: "no-cache" });
  if (!resp.ok) {
    throw new Error(`無法載入 data.json（HTTP ${resp.status}）`);
  }
  const payload = await resp.json();
  const summary = payload.summary || {};
  const manifest = payload.manifest || {};
  const records = payload.records || [];

  const matches = new Map();
  const roundsByMatch = new Map();
  const turnsByMR = new Map();
  let seedReveal = null;

  for (const r of records) {
    if (r.kind === "match_summary") {
      matches.set(r.match_id, r);
    } else if (r.kind === "round_result") {
      if (!roundsByMatch.has(r.match_id)) roundsByMatch.set(r.match_id, []);
      roundsByMatch.get(r.match_id).push(r);
    } else if (r.kind === "live_turn") {
      const key = `${r.match_id}:${r.round_num}:${r.deal_num}`;
      if (!turnsByMR.has(key)) turnsByMR.set(key, []);
      turnsByMR.get(key).push(r);
    } else if (r.kind === "seed_reveal") {
      seedReveal = r;
    }
  }

  for (const list of roundsByMatch.values()) {
    list.sort((a, b) => a.round_num - b.round_num);
  }
  for (const list of turnsByMR.values()) {
    list.sort((a, b) => a.turn_num - b.turn_num);
  }

  const allMatchIds = ["M1", "M2", "M3", "M4", "M5", "M6"].filter((id) => matches.has(id));

  // Header metadata line strictly from data.json
  const metaLine = document.getElementById("meta-line");
  const legalLabel =
    summary.first_try_legal_turns === summary.total_turns
      ? `${summary.total_turns || 0} 手全數合法`
      : `${summary.first_try_legal_turns || 0}/${summary.total_turns || 0} 手合法`;
  metaLine.textContent = [
    summary.test_date_tw || "",
    summary.rule_version || "",
    `${summary.total_matches || 0} 場`,
    `${summary.total_rounds || 0} 把`,
    legalLabel,
    `總花費 US$${Number(summary.total_cost_usd || 0).toFixed(2)}`,
  ]
    .filter(Boolean)
    .join(" · ");

  let selectedMatch = allMatchIds[0] || "M1";
  let selectedRound = 1;

  function applyHashRoute(route) {
    if (!route || !matches.has(route.matchId)) return false;
    const mRounds = roundsByMatch.get(route.matchId) || [];
    const safeRound =
      route.roundNum >= 1 && route.roundNum <= mRounds.length ? route.roundNum : 1;
    selectedMatch = route.matchId;
    selectedRound = safeRound;
    return true;
  }

  const hadDeepLink = applyHashRoute(parseHashRoute());

  const bracketGrid = document.getElementById("bracket-grid");
  const matchBanner = document.getElementById("match-banner");
  const roundSelector = document.getElementById("round-selector");
  const roundStage = document.getElementById("round-stage");
  const replaySection = document.getElementById("replay-section");
  const replayHeading = document.getElementById("replay-heading");

  function matchWinScore(mid, pid) {
    const m = matches.get(mid);
    if (!m) return 0;
    const opp = m.p1 === pid ? m.p2 : m.p1;
    return 3 - Number(m.final_scores[opp] || 0);
  }

  function syncHash() {
    const nextHash = `#${selectedMatch.toLowerCase()}-r${selectedRound}`;
    if (window.location.hash !== nextHash) {
      history.replaceState(null, "", nextHash);
    }
  }

  window.addEventListener("hashchange", () => {
    if (applyHashRoute(parseHashRoute())) {
      render("heading");
    }
  });

  function renderBracket() {
    bracketGrid.replaceChildren();
    const columns = [
      { title: "首輪（勝部首輪）", ids: ["M1", "M2"] },
      { title: "第二輪（勝部決賽・敗部首輪）", ids: ["M3", "M4"] },
      { title: "決賽階段（敗部決賽・總決賽）", ids: ["M5", "M6"] },
    ];

    for (const col of columns) {
      const colEl = el("div", "bracket-col");
      colEl.append(el("p", "bracket-col-title", col.title));
      for (const mid of col.ids) {
        const m = matches.get(mid);
        if (!m) continue;
        const active = selectedMatch === mid;
        const mRounds = roundsByMatch.get(mid) || [];

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "bracket-match";
        btn.setAttribute("aria-pressed", String(active));

        const head = el("div", "bm-head");
        head.append(
          el("span", "", MATCH_LABELS[mid] || mid),
          el("span", active ? "bm-tag-active" : "", active ? "查看中" : `共 ${mRounds.length} 把`)
        );
        btn.append(head);

        for (const pid of [m.p1, m.p2]) {
          const isWin = m.winner === pid;
          const row = el("div", isWin ? "bm-row bm-row-win" : "bm-row bm-row-lose");
          const leftWrap = el("span", "bm-player");
          leftWrap.append(playerBadge(pid, 18));
          if (mid === "M6" && isWin) {
            leftWrap.append(svgUse("trophy", 15, 15, "brand-svg", "冠軍"));
          }
          row.append(leftWrap, el("span", "bm-score", String(matchWinScore(mid, pid))));
          btn.append(row);
        }

        btn.addEventListener("click", () => {
          selectedMatch = mid;
          selectedRound = 1;
          syncHash();
          render("heading");
          scrollToEl(replaySection);
        });

        colEl.append(btn);
      }
      bracketGrid.append(colEl);
    }
  }

  function renderStandings() {
    const listEl = document.getElementById("standings-list");
    listEl.replaceChildren();
    const standings = summary.standings || {};
    for (const place of ["1st", "2nd", "3rd", "4th"]) {
      const pid = standings[place];
      const rowData = summary.per_model ? summary.per_model[pid] : null;
      if (!pid || !rowData) continue;
      const isChamp = place === "1st";
      const row = el("div", isChamp ? "standing-row standing-champ" : "standing-row");

      const left = el("div", "standing-left");
      const rank = el("span", "standing-rank");
      if (isChamp) {
        rank.append(svgUse("trophy", 18, 18, "brand-svg"));
      }
      rank.append(el("span", "", PLACE_LABELS[place] || place));
      left.append(rank, playerBadge(pid, isChamp ? 22 : 18));

      const rec = el(
        "span",
        "standing-rec",
        `${rowData.match_wins} 勝 ${rowData.match_losses} 敗（${rowData.round_wins}–${rowData.round_losses} 把）`
      );
      row.append(left, rec);
      listEl.append(row);
    }

    const oddsEl = document.getElementById("odds-callout");
    oddsEl.replaceChildren();
    const staticPct = computeStaticPlus3Pct();
    oddsEl.append(
      el("span", "", "需要對手自己湊 3 顆的喊法：隨機公式算出來只有 "),
      el("strong", "", `${staticPct}%`),
      el("span", "", `，但這場實測被開了 ${summary.challenged_plus3_total} 次，有 ${summary.challenged_plus3_true} 次是真的（`),
      el("strong", "", `${Math.round(summary.challenged_plus3_pct)}%`),
      el("span", "", "）。")
    );

    const tbody = document.getElementById("standings-body");
    tbody.replaceChildren();
    for (const place of ["1st", "2nd", "3rd", "4th"]) {
      const pid = standings[place];
      const rowData = summary.per_model ? summary.per_model[pid] : null;
      if (!pid || !rowData) continue;
      const tr = document.createElement("tr");
      const tdName = document.createElement("td");
      tdName.append(playerBadge(pid, 16));
      const sign = rowData.prob_mean_diff_vs_baseline >= 0 ? "+" : "";
      tr.append(
        el("td", "", PLACE_LABELS[place] || place),
        tdName,
        el("td", "", `${rowData.model_id} (${rowData.pinned_tag})`),
        el("td", "", `${rowData.match_wins}-${rowData.match_losses} 場（${rowData.round_wins}-${rowData.round_losses} 把）`),
        el("td", "", `${rowData.call_rate_pct}%（${rowData.call_wins}/${rowData.call_total} 勝）`),
        el("td", "", `${sign}${rowData.prob_mean_diff_vs_baseline} 百分點`),
        el("td", "", `${rowData.avg_reasoning_tokens} tokens`),
        el("td", "", `US$${Number(rowData.cost_usd).toFixed(4)}`)
      );
      tbody.append(tr);
    }
  }

  function renderReplay(focusTarget) {
    const m = matches.get(selectedMatch);
    const mRounds = roundsByMatch.get(selectedMatch) || [];
    if (!m || mRounds.length === 0) return;

    if (selectedRound < 1 || selectedRound > mRounds.length) {
      selectedRound = 1;
    }

    const loser = m.winner === m.p1 ? m.p2 : m.p1;
    matchBanner.replaceChildren();
    matchBanner.append(
      el("strong", "", `${MATCH_LABELS[selectedMatch] || selectedMatch} ·`),
      playerBadge(m.p1, 18),
      el("span", "match-vs", "VS"),
      playerBadge(m.p2, 18),
      el(
        "span",
        "match-status",
        `· ${DISPLAY_NAMES[m.winner]} ${matchWinScore(selectedMatch, m.winner)}:${matchWinScore(selectedMatch, loser)} 勝出`
      )
    );

    let activeRoundBtn = null;
    roundSelector.replaceChildren();
    for (const rr of mRounds) {
      const label = `第 ${rr.round_num} 把（${DISPLAY_NAMES[rr.resolution.winner]} 勝）`;
      const btn = el("button", "round-btn", label);
      btn.type = "button";
      const isSelected = rr.round_num === selectedRound;
      btn.setAttribute("aria-pressed", String(isSelected));
      if (isSelected) activeRoundBtn = btn;
      btn.addEventListener("click", () => {
        selectedRound = rr.round_num;
        syncHash();
        renderReplay("round-btn");
      });
      roundSelector.append(btn);
    }

    roundStage.replaceChildren();
    const rr = mRounds.find((r) => r.round_num === selectedRound);
    if (!rr) return;

    const dealTurns = turnsByMR.get(`${selectedMatch}:${rr.round_num}:${rr.deal_num}`) || [];

    // Compute exact start-of-round hearts from turn 1
    const startHearts = {};
    if (dealTurns.length > 0) {
      const first = dealTurns[0];
      const opp = first.player === m.p1 ? m.p2 : m.p1;
      startHearts[first.player] = first.my_hearts;
      startHearts[opp] = first.opp_hearts;
    }

    // Tabletop Hands Bar (Neutral ivory — face switches inside 21 of 26 rounds!)
    const handsRow = el("div", "hands-row");
    for (const [seatIdx, pid] of [m.p1, m.p2].entries()) {
      const isRightSeat = seatIdx === 1;
      const seat = el(
        "div",
        `hand-seat ${isRightSeat ? "hand-seat-right" : "hand-seat-left"} seat-edge-${pid}`
      );
      const top = el("div", "hand-seat-top");
      const idGroup = el("div", "hand-seat-id");
      idGroup.append(playerBadge(pid, 20));
      if (typeof startHearts[pid] === "number") {
        idGroup.append(heartsEl(startHearts[pid], 3, 15));
      }
      top.append(idGroup);
      if (pid === rr.starter) {
        top.append(el("span", "starter-tag", "本把先手"));
      }

      const diceRow = el("div", "dice-row");
      for (const d of rr.dice[pid] || []) {
        diceRow.append(dieUnitEl(d, 40));
      }
      seat.append(top, diceRow);
      handsRow.append(seat);
    }
    roundStage.append(handsRow);

    // Visual Legend: Solid Speech Bubble | Dashed Private Note (opponent hidden hand floats borderless opposite)
    const legend = el("div", "chat-legend");
    const legendTalk = el("span", "legend-item legend-talk");
    legendTalk.append(
      svgUse("icon-speech", 14, 14, "legend-svg"),
      el("span", "", "實線框：牌桌喊話")
    );
    const legendNote = el("span", "legend-item legend-note");
    legendNote.append(
      svgUse("icon-lock", 14, 14, "legend-svg"),
      el("span", "", "虛線框：AI 視角與私下筆記（對面為對手暗牌與全桌真偽）")
    );
    legend.append(legendTalk, legendNote);
    roundStage.append(legend);

    // Left/Right Conversation Thread (p1 anchored left, p2 anchored right; God-view card sits in opposite lane!)
    const list = el("ol", "chat-thread");
    for (const t of dealTurns) {
      const isRight = t.player === m.p2;
      const isCall = t.action === "call";
      const prevBid = Array.isArray(t.prev_bid) && t.prev_bid.length === 2 ? t.prev_bid : null;
      const targetQty = isCall ? (prevBid ? Number(prevBid[0]) : null) : Number(t.quantity);
      const targetFace = isCall ? (prevBid ? Number(prevBid[1]) : null) : Number(t.face);
      const oppPid = t.player === m.p1 ? m.p2 : m.p1;
      const ownDice = Array.isArray(t.own_dice) && t.own_dice.length > 0 ? t.own_dice : rr.dice[t.player] || [];
      const oppDice = rr.dice[oppPid] || [];

      const li = el("li", `chat-turn-row ${isRight ? "row-right" : "row-left"}`);
      const speakerCol = el("div", `turn-speaker ${isRight ? "turn-right" : "turn-left"}`);

      // Speaker header above bubble
      const head = el("div", "chat-turn-head");
      const movePill = el("span", isCall ? "move-pill move-call" : "move-pill");
      if (!isCall && targetQty !== null && targetFace !== null) {
        movePill.append(
          el("span", "", `喊 ${targetQty} 個`),
          svgUse(`die-${targetFace}`, 18, 18, "inline-die", `${targetFace} 點`)
        );
      } else if (isCall && targetQty !== null && targetFace !== null) {
        movePill.append(
          el("span", "", `開 ${targetQty} 個`),
          svgUse(`die-${targetFace}`, 18, 18, "inline-die", `${targetFace} 點`)
        );
      } else {
        movePill.textContent = "開牌！";
      }
      head.append(
        el("span", "turn-num", `第 ${t.turn_num} 手`),
        playerBadge(t.player, 18),
        heartsEl(t.my_hearts, 3, 14),
        movePill
      );

      // 1) Spoken Dialogue Bubble (Solid surface + brand accent + speech icon)
      const speechCls = [
        "speech-bubble",
        isRight ? "speech-right" : "speech-left",
        isCall ? "speech-call" : `speech-brand-${t.player}`,
      ].join(" ");
      const speech = el("div", speechCls);
      const speechTag = el("div", "bubble-tag bubble-tag-speech");
      speechTag.append(
        svgUse("icon-speech", 13, 13, "bubble-tag-svg"),
        el("span", "", "牌桌喊話")
      );
      speech.append(speechTag, el("p", "speech-text", `「${t.table_talk || ""}」`));

      // 2) Private Note Card (100% strictly what THIS model knows — zero opponent leak!)
      const thought = el("div", `thought-bubble ${isRight ? "thought-right" : "thought-left"}`);

      const thoughtTop = el("div", "thought-top");
      const noteTag = el("span", "bubble-tag bubble-tag-note");
      noteTag.append(
        svgUse("icon-lock", 13, 13, "bubble-tag-svg"),
        el("span", "", "私下筆記")
      );
      thoughtTop.append(noteTag);

      let ownMatch = 0;
      let oppMatch = 0;
      const hasTarget = targetQty !== null && targetFace !== null && ownDice.length > 0;
      if (hasTarget) {
        ownMatch = countMatchingFace(ownDice, targetFace);
        oppMatch = countMatchingFace(oppDice, targetFace);
        const gap = targetQty - ownMatch;
        const selfEnough = gap <= 0;
        const selfText = selfEnough
          ? `自己 ${ownMatch} 顆・自己就夠`
          : isCall
            ? `自己 ${ownMatch} 顆・對手要有 ${gap} 顆`
            : `自己 ${ownMatch} 顆・還要對手 ${gap} 顆`;
        thoughtTop.append(el("span", selfEnough ? "hand-pill hand-pill-enough" : "hand-pill", selfText));
      }

      thought.append(thoughtTop);

      if (hasTarget) {
        const selfRow = el("div", "self-dice-strip");
        const selfLabel = el("span", "dice-group-label");
        selfLabel.append(
          svgUse(`logo-${t.player}`, 13, 13, `brand-svg brand-${t.player}`),
          el("span", "", "自己手牌")
        );
        selfRow.append(
          selfLabel,
          miniDiceStripEl(ownDice, targetFace, `${DISPLAY_NAMES[t.player]} 自己手牌`, 23),
          el("span", "dice-group-count", `${ownMatch} 顆`)
        );
        thought.append(selfRow);
      }

      thought.append(el("p", "thought-text", t.strategy_note || ""));

      // Previous-bid probability footer (always names the opponent's exact previous bid; omitted on opening bids!)
      if (prevBid) {
        const prevQty = Number(prevBid[0]);
        const prevFace = Number(prevBid[1]);
        const basePct =
          t.analytics && t.analytics.prev_bid_baseline_prob_pct !== undefined
            ? `${t.analytics.prev_bid_baseline_prob_pct}%`
            : "—";
        const selfEst =
          t.prior_bid_prob !== null && t.prior_bid_prob !== undefined
            ? `自估 ${t.prior_bid_prob}%`
            : "未自估";

        const probRow = el("div", "thought-prob");
        probRow.append(
          el("span", "", `對手喊的 ${prevQty} 個`),
          svgUse(`die-${prevFace}`, 15, 15, "inline-die", `${prevFace} 點`),
          el("span", "", `：${selfEst} ｜ 隨機公式 ${basePct}`)
        );
        thought.append(probRow);
      }

      speakerCol.append(head, speech, thought);
      li.append(speakerCol);

      // 3) Borderless Spectator Peek in the opposite lane (just truth chip + opponent's hidden dice — zero box fatigue!)
      if (hasTarget) {
        const totalActual = ownMatch + oppMatch;
        const tableEnough = totalActual >= targetQty;

        const godPeek = el("aside", `turn-godview ${isRight ? "god-left" : "god-right"}`);
        godPeek.setAttribute("aria-label", `第 ${t.turn_num} 手對手暗牌與全桌結果`);

        const truthText = tableEnough
          ? `全桌 ${totalActual}/${targetQty} 顆・夠數`
          : `全桌 ${totalActual}/${targetQty} 顆・不夠`;
        const truthChip = el("span", tableEnough ? "truth-pill truth-ok" : "truth-pill truth-short", truthText);

        const oppRow = el("div", "god-dice-row");
        oppRow.append(
          svgUse(`logo-${oppPid}`, 15, 15, `brand-svg brand-${oppPid}`),
          miniDiceStripEl(oppDice, targetFace, `${DISPLAY_NAMES[oppPid]} 暗牌`, 24),
          el("span", "dice-group-count", `${oppMatch} 顆`)
        );

        godPeek.append(truthChip, oppRow);
        li.append(godPeek);
      }

      list.append(li);
    }
    roundStage.append(list);

    // Showdown Verdict Strip (Both hands highlighted for the challenged face + unchallenged false-bid footnote)
    const res = rr.resolution;
    const strip = el("div", "showdown-strip");
    const copy = el("div", "showdown-copy");
    copy.append(
      el("p", "showdown-title", `${DISPLAY_NAMES[res.winner]} 贏下這把（${DISPLAY_NAMES[res.loser]} 扣 1 顆心）`)
    );

    if (res.challenged_bid) {
      const qty = Number(res.challenged_bid[0]);
      const face = Number(res.challenged_bid[1]);
      const p1Dice = rr.dice[m.p1] || [];
      const p2Dice = rr.dice[m.p2] || [];
      const leftC = countMatchingFace(p1Dice, face);
      const rightC = countMatchingFace(p2Dice, face);

      const handsBox = el("div", "showdown-hands");
      for (const [pid, pDice, pCount] of [
        [m.p1, p1Dice, leftC],
        [m.p2, p2Dice, rightC],
      ]) {
        const sRow = el("div", "showdown-hand-row");
        sRow.append(
          playerBadge(pid, 16),
          miniDiceStripEl(pDice, face, `${DISPLAY_NAMES[pid]} 亮牌`),
          el("span", "showdown-count", `${pCount} 顆`)
        );
        handsBox.append(sRow);
      }
      copy.append(handsBox);

      const detail = el("p", "showdown-detail");
      detail.append(
        el("span", "", `開牌驗證 ${qty} 個`),
        svgUse(`die-${face}`, 18, 18, "inline-die", `${face} 點`),
        el(
          "span",
          "",
          ` → 共 ${res.total_actual} 顆（${res.bid_succeeded ? "夠數，喊的人贏" : "不夠，開的人贏"}）`
        )
      );
      copy.append(detail);

      // Quiet footnote for any earlier unchallenged bid in this round that was actually short on the whole table
      const unchallengedFalse = [];
      const lastBidIdx = dealTurns.length - 2;
      for (let i = 0; i < lastBidIdx; i += 1) {
        const bt = dealTurns[i];
        if (bt.action !== "bid" || bt.quantity == null || bt.face == null) continue;
        const bFace = Number(bt.face);
        const bQty = Number(bt.quantity);
        const actual = countMatchingFace(p1Dice, bFace) + countMatchingFace(p2Dice, bFace);
        if (actual < bQty) {
          unchallengedFalse.push({ turn: bt, actual });
        }
      }
      if (unchallengedFalse.length > 0) {
        const noteP = el("p", "unchallenged-note");
        noteP.append(el("span", "", "沒被開的喊法："));
        unchallengedFalse.forEach((item, idx) => {
          if (idx > 0) noteP.append(el("span", "", "；"));
          noteP.append(
            el("span", "", `第 ${item.turn.turn_num} 手 ${DISPLAY_NAMES[item.turn.player]} 喊 ${item.turn.quantity} 個`),
            svgUse(`die-${item.turn.face}`, 15, 15, "inline-die", `${item.turn.face} 點`),
            el("span", "", `，全桌其實只有 ${item.actual} 顆`)
          );
        });
        copy.append(noteP);
      }
    } else {
      copy.append(el("p", "showdown-detail", `判定：${res.type}`));
    }
    strip.append(copy);

    if (selectedRound < mRounds.length) {
      const nextBtn = el("button", "btn-primary", `看第 ${selectedRound + 1} 把 →`);
      nextBtn.type = "button";
      nextBtn.addEventListener("click", () => {
        selectedRound += 1;
        syncHash();
        renderReplay("heading");
        scrollToEl(replaySection);
      });
      strip.append(nextBtn);
    } else {
      const nextMatchIdx = allMatchIds.indexOf(selectedMatch) + 1;
      const nextMid = nextMatchIdx < allMatchIds.length ? allMatchIds[nextMatchIdx] : null;
      if (nextMid) {
        const nextMBtn = el("button", "btn-primary", `看下一場（${MATCH_LABELS[nextMid]}）→`);
        nextMBtn.type = "button";
        nextMBtn.addEventListener("click", () => {
          selectedMatch = nextMid;
          selectedRound = 1;
          syncHash();
          render("heading");
          scrollToEl(replaySection);
        });
        strip.append(nextMBtn);
      }
    }

    roundStage.append(strip);

    if (focusTarget === "round-btn" && activeRoundBtn) {
      activeRoundBtn.focus({ preventScroll: true });
    } else if (focusTarget === "heading" && replayHeading) {
      replayHeading.focus({ preventScroll: true });
    }
  }

  function render(focusTarget) {
    renderBracket();
    renderReplay(focusTarget);
  }

  // Verification hashes inside <details>
  const hashList = document.getElementById("hash-list");
  const hashRows = [
    ["seed_sha256（賽前鎖定）", manifest.seed_sha256 || "—"],
    ["seed_hex（賽後公開驗證種子）", seedReveal ? seedReveal.seed_hex : "—"],
    ["prompt_sha256", manifest.prompt_sha256 || "—"],
    ["referee_sha256", manifest.referee_sha256 || "—"],
    ["原始帳本 SHA-256", summary.source_ledger_sha256 || "—"],
  ];
  for (const [label, val] of hashRows) {
    hashList.append(el("dt", "", label), el("dd", "", val));
  }

  const copyBtn = document.getElementById("copy-cmd-btn");
  const cmdEl = document.getElementById("verify-cmd");
  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(cmdEl.textContent || "");
      copyBtn.textContent = "已複製";
      setTimeout(() => {
        copyBtn.textContent = "複製指令";
      }, 1500);
    } catch {
      copyBtn.textContent = "請手動複製";
    }
  });

  renderStandings();
  render(null);
  if (hadDeepLink && replaySection) {
    replaySection.scrollIntoView({ behavior: "auto", block: "start" });
  }
}

init().catch((err) => {
  const metaLine = document.getElementById("meta-line");
  if (metaLine) {
    metaLine.textContent = "載入對局資料失敗";
  }
  const stage = document.getElementById("round-stage");
  if (stage) {
    stage.textContent = `載入對局資料失敗：${err.message}`;
  }
});
