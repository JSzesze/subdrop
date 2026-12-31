/* Cadence rules shared with scripts/cadence.py. Keep the two in lockstep. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.SubdropFreshness = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const WEEKLY_POSITIONS = 50;
  const MONTHLY_POSITIONS = 150;
  const WEEKLY_DAYS = 7;
  const MONTHLY_DAYS = 30;
  const QUARTERLY_DAYS = 90;

  function hasRank(service) {
    return Object.prototype.hasOwnProperty.call(service, "rank") && service.rank != null;
  }

  function parseDate(iso) {
    if (typeof iso !== "string") return null;
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
    if (!match) return null;
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    const time = Date.UTC(year, month - 1, day);
    const parsed = new Date(time);
    if (
      parsed.getUTCFullYear() !== year ||
      parsed.getUTCMonth() !== month - 1 ||
      parsed.getUTCDate() !== day
    ) {
      return null;
    }
    return time;
  }

  function ageDays(checked, asOf) {
    const start = parseDate(checked);
    const end = parseDate(asOf);
    if (start == null || end == null) return null;
    return Math.round((end - start) / 86400000);
  }

  function order(services) {
    const ranked = [];
    const unranked = [];
    for (const service of services) {
      (hasRank(service) ? ranked : unranked).push(service);
    }
    ranked.sort((a, b) => b.rank - a.rank || String(a.id).localeCompare(String(b.id)));
    unranked.sort((a, b) => String(a.id).localeCompare(String(b.id)));
    return ranked.concat(unranked);
  }

  function cadenceForPosition(position) {
    if (position <= WEEKLY_POSITIONS) return ["weekly", WEEKLY_DAYS];
    if (position <= WEEKLY_POSITIONS + MONTHLY_POSITIONS) return ["monthly", MONTHLY_DAYS];
    return ["quarterly", QUARTERLY_DAYS];
  }

  function annotate(services, asOf) {
    return order(services).map((service, index) => {
      const position = index + 1;
      const [cadence, thresholdDays] = cadenceForPosition(position);
      const age = ageDays(service.priceCheckedAt, asOf);
      return {
        id: service.id,
        position,
        cadence,
        thresholdDays,
        ageDays: age,
        stale: age == null || age > thresholdDays,
        priceCheckedAt: typeof service.priceCheckedAt === "string" ? service.priceCheckedAt : null,
      };
    });
  }

  function summarize(services, asOf) {
    const rows = annotate(services, asOf);
    const byCadence = {};
    for (const cadence of ["weekly", "monthly", "quarterly"]) {
      const group = rows.filter((row) => row.cadence === cadence);
      const stale = group.filter((row) => row.stale).length;
      byCadence[cadence] = { records: group.length, fresh: group.length - stale, stale };
    }
    const stale = rows.filter((row) => row.stale).length;
    return {
      asOf,
      thresholds: {
        weeklyDays: WEEKLY_DAYS,
        monthlyDays: MONTHLY_DAYS,
        quarterlyDays: QUARTERLY_DAYS,
        weeklyPositions: WEEKLY_POSITIONS,
        monthlyPositions: MONTHLY_POSITIONS,
      },
      total: rows.length,
      fresh: rows.length - stale,
      stale,
      byCadence,
      rows,
    };
  }

  return {
    WEEKLY_POSITIONS,
    MONTHLY_POSITIONS,
    WEEKLY_DAYS,
    MONTHLY_DAYS,
    QUARTERLY_DAYS,
    annotate,
    summarize,
  };
});
