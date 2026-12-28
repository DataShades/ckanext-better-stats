import { VIZ, VizType } from "./bstats-types";
import { getRenderer } from "./bstats-viz";
import { hasActiveFilters, selectFilterOption, withFilters } from "./bstats-metric-filters";

declare const echarts: any;
declare const bootstrap: any;
declare const Tablesort: any;

ckan.module("bstats-stats-manager", function ($: any) {
    return {
        initialize() {
            $.proxyAll(this, /_/);
            new BetterStatsManager(this.el[0]);
        },
    };
});


class BetterStatsManager {
    // Below this row count a search box adds clutter without adding value.
    private static readonly TABLE_SEARCH_MIN_ROWS = 8;

    private container: HTMLElement;
    private charts: Record<string, any>;
    private currentVizTypes: Record<string, VizType>;
    private loadTimes: Record<string, number>;
    // Latest load per card, so a slower, older response (e.g. after a quick
    // filter change) cannot overwrite a newer one.
    private loadSeq: Record<string, number> = {};
    private defaultViz: VizType;

    constructor(container: HTMLElement) {
        this.container = container;
        this.charts = {};
        this.currentVizTypes = {};
        this.loadTimes = {};
        this.defaultViz = VIZ.CHART;
        this.init();
    }

    init() {
        this._bindEvents();
        this._startCacheAgeTimer();
        this.loadAllMetrics();
        this.container.querySelectorAll("[data-bs-toggle='tooltip']").forEach(
            (el) => new bootstrap.Tooltip(el)
        );
        // Expose the instance so modules that init after us (and thus miss
        // the pub-sub event) can still pick it up synchronously.
        (window as any).bstatsManager = this;
        ckan.pubsub.publish("bstats:manager-ready", this);
    }

    _bindEvents() {
        // Pill viz switcher
        this.container.addEventListener("click", (e) => {
            const pill = (e.target as Element).closest(".viz-pill") as HTMLElement | null;
            if (pill && !pill.classList.contains("active")) {
                this.switchVisualization(pill.dataset.metric!, pill.dataset.type!, pill);
            }
        });

        // Refresh button — pass the card container so the right instance is refreshed
        this.container.addEventListener("click", (e) => {
            const btn = (e.target as Element).closest(".refresh-metric") as HTMLElement | null;
            if (btn) {
                const card = btn.closest<HTMLElement>(".metric-container") ?? undefined;
                this.refreshMetric(btn.dataset.metric!, card);
            }
        });

        // Share — copy standalone link to clipboard
        this.container.addEventListener("click", (e) => {
            const btn = (e.target as Element).closest(".share-metric") as HTMLElement | null;
            if (btn) this.shareMetric(btn.dataset.metric!, btn);
        });

        // Refresh all
        document.getElementById("refresh-all")?.addEventListener("click", () => {
            this.refreshAllMetrics();
        });

        // Retry on error
        this.container.addEventListener("click", (e) => {
            const btn = (e.target as Element).closest(".retry-btn") as HTMLElement | null;
            if (btn) this.refreshMetric(btn.dataset.metric!, btn.closest<HTMLElement>(".metric-container") ?? undefined);
        });

        // Card filter — reload just this card with the new selection
        this.container.addEventListener("click", (e) => {
            const option = (e.target as Element).closest<HTMLElement>(".metric-filter-option");
            if (!option) return;

            const card = selectFilterOption(option);
            if (!card) return;

            const contentId = card.dataset.contentId ?? card.dataset.metric!;
            this.loadMetric(
                card.dataset.metric!,
                this.currentVizTypes[contentId] || this._toVizType(card.dataset.defaultViz),
                false,
                card,
            );
        });
    }

    async loadAllMetrics() {
        const containers = [...this.container.querySelectorAll<HTMLElement>(".metric-container")];
        if (!containers.length) return;

        const vizOverride = this._toVizType(new URLSearchParams(window.location.search).get("viz"));

        if (vizOverride) {
            for (const c of containers) {
                await this.loadMetric(c.dataset.metric!, vizOverride, false, c);
            }
        } else {
            await this._loadBatch(containers);
        }
    }

    _toVizType(s: string | null | undefined): VizType | undefined {
        if (!s) return undefined;
        const builtins = Object.values(VIZ) as readonly string[];
        // Accept a built-in id, or any type an extension has registered a
        // renderer for.
        return builtins.includes(s) || getRenderer(s) ? (s as VizType) : undefined;
    }

    // Load a single metric into a specific container (or auto-detect the first matching container).
    async loadMetric(metricName: string, vizType = this.defaultViz, refresh = false, container?: HTMLElement) {
        const c = container
            ?? this.container.querySelector<HTMLElement>(`.metric-container[data-content-id="${metricName}"]`)
            ?? this.container.querySelector<HTMLElement>(`.metric-container[data-metric="${metricName}"]`);
        const contentId = c?.dataset.contentId ?? metricName;
        const el = document.getElementById(`metric-${contentId}`);
        if (!el) return;

        const seq = (this.loadSeq[contentId] ?? 0) + 1;
        this.loadSeq[contentId] = seq;

        this._disposeChartById(contentId);

        el.innerHTML = this._skeletonHTML();

        try {
            const url = withFilters(
                ckan.url(`/better_stats/metric/${metricName}?type=${vizType}${refresh ? "&refresh=true" : ""}`),
                c,
            );
            const resp = await fetch(url);
            const data = await resp.json();
            if (this.loadSeq[contentId] !== seq) return;

            if (data.error) throw new Error(data.error);

            const servedType = data.type || vizType;
            el.innerHTML = "";
            this._setCaption(c, data.caption);
            this.renderMetric(el, data, servedType, contentId);
            this.currentVizTypes[contentId] = servedType;
            this._updatePills(metricName, servedType, c ?? undefined);
            this.loadTimes[metricName] = Date.now();
            this._updateCacheAge(metricName);
        } catch (err) {
            if (this.loadSeq[contentId] !== seq) return;
            this._setCaption(c, null);
            el.replaceChildren(this._errorEl(metricName, (err as Error).message));
        }
    }

    // Fill the card's caption line (``MetricBase.get_caption``), if it has one.
    _setCaption(card: HTMLElement | null | undefined, caption: unknown) {
        const el = card?.querySelector<HTMLElement>(".metric-caption");
        if (el) el.textContent = caption === null || caption === undefined ? "" : String(caption);
    }

    renderMetric(container: HTMLElement, data: any, vizType: VizType, contentId?: string) {
        const id = contentId ?? data.name;
        switch (vizType) {
            case VIZ.CHART: this.renderChart(container, data, id); return;
            case VIZ.TABLE: this.renderTable(container, data, id); return;
            case VIZ.CARD: this.renderCard(container, data); return;
            case VIZ.PROGRESS: this.renderProgress(container, data); return;
            case VIZ.STAT: this.renderStat(container, data); return;
        }

        // Custom visualization registered by an extension via
        // ckan.bstats.registerRenderer(type, fn).
        const renderer = getRenderer(vizType);
        if (renderer) {
            renderer(container, data, {
                contentId: id,
                theme: this._isDark() ? "dark" : "default",
                manager: this,
            });
        } else {
            container.appendChild(this._unknownVizEl(vizType));
        }
    }

    renderChart(container: HTMLElement, data: any, contentId?: string) {
        const id = contentId ?? data.name;
        const chartData = data.data;

        if (this._isChartEmpty(chartData)) {
            container.appendChild(this._emptyEl());
            return;
        }

        this._disposeChartById(id);

        if (chartData.type === "multi") {
            const wrapper = this._el("div", { className: "metric-chart-multi" });
            container.appendChild(wrapper);

            this.charts[id] = chartData.charts.map((sub: any) => {
                const item = this._el("div", { className: "metric-chart-item" });
                wrapper.appendChild(item);
                return this._createChart(item, sub);
            });
        } else {
            this.charts[id] = this._createChart(container, chartData);
        }
    }

    renderTable(container: HTMLElement, data: any, contentId?: string) {
        const tableData = data.data;

        if (!tableData?.rows?.length) {
            container.appendChild(this._emptyEl());
            return;
        }

        const wrapper = this._el("div", { className: "metric-table-wrapper" });
        const table = this._el("table", { className: "metric-table", id: `table-${contentId}` });
        const thead = this._el("thead");
        const headerRow = this._el("tr");

        (tableData.headers || []).forEach((h: string) => {
            headerRow.appendChild(this._el("th", { textContent: h }));
        });

        thead.appendChild(headerRow);
        table.appendChild(thead);

        const tbody = this._el("tbody");
        (tableData.rows || []).forEach((row: any[]) => {
            const tr = this._el("tr");
            row.forEach((cell) => {
                const td = this._el("td");

                if (cell !== null && typeof cell === "object" && cell.url) {
                    const a = this._el("a", { textContent: cell.text ?? cell.url, href: cell.url });
                    td.appendChild(a);
                } else {
                    td.textContent = cell;
                }

                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });

        table.appendChild(tbody);

        // Row search — only worth showing once a table has enough rows to
        // make scanning by eye impractical. Purely client-side: it hides
        // already-rendered <tr> elements, it does not refetch or recompute
        // the metric, so it plays nicely with Tablesort re-ordering rows
        // (hidden rows just carry their inline display:none along when moved).
        let noResults: HTMLElement | undefined;
        if (tableData.rows.length > BetterStatsManager.TABLE_SEARCH_MIN_ROWS) {
            noResults = this._el("div", {
                className: "metric-table-no-results",
                textContent: "No matching rows",
            });
            noResults.style.display = "none";
            wrapper.appendChild(this._createTableSearchBar(table, noResults));
        }

        wrapper.appendChild(table);
        if (noResults) wrapper.appendChild(noResults);
        container.appendChild(wrapper);

        // Sortable table
        new Tablesort(table);
    }

    _createTableSearchBar(table: HTMLTableElement, noResults: HTMLElement): HTMLElement {
        const bar = this._el("div", { className: "metric-table-search" });
        bar.appendChild(this._el("i", { className: "fa fa-search metric-table-search-icon" }));

        const input = this._el("input", {
            type: "text",
            className: "metric-table-search-input",
            placeholder: "Search table…",
        }) as HTMLInputElement;
        input.addEventListener("input", () => this._filterTableRows(table, noResults, input.value));

        bar.appendChild(input);
        return bar;
    }

    _filterTableRows(table: HTMLTableElement, noResults: HTMLElement, query: string) {
        const q = query.trim().toLowerCase();
        const rows = [...(table.tBodies[0]?.rows ?? [])];
        let visible = 0;

        rows.forEach((row) => {
            const match = !q || (row.textContent || "").toLowerCase().includes(q);
            row.style.display = match ? "" : "none";
            if (match) visible++;
        });

        noResults.style.display = q && visible === 0 ? "block" : "none";
    }

    renderProgress(container: HTMLElement, data: any) {
        const items = data.data?.items;
        if (!items?.length) {
            container.innerHTML = '<div class="alert alert-info">No data available</div>';
            return;
        }
        const wrapper = this._el("div", { className: "metric-progress" });
        items.forEach((item: any) => {
            const pct = Math.min(100, Math.round((item.value / item.max) * 100));
            const color = pct > 90 ? "danger" : pct > 70 ? "warning" : "success";

            const row = this._el("div", { className: "metric-progress-item" });
            const header = this._el("div", { className: "d-flex justify-content-between mb-1" });
            header.appendChild(this._el("span", { textContent: String(item.label ?? "") }));
            header.appendChild(this._el("span", {
                className: "text-muted",
                textContent: `${item.value} / ${item.max} ${item.unit}`,
            }));

            const bar = this._el("div", { className: "progress" });
            const fill = this._el("div", { className: `progress-bar bg-${color}` });
            fill.style.width = `${pct}%`;
            fill.setAttribute("role", "progressbar");
            fill.setAttribute("aria-valuenow", String(pct));
            fill.setAttribute("aria-valuemin", "0");
            fill.setAttribute("aria-valuemax", "100");
            bar.appendChild(fill);

            row.append(header, bar);
            wrapper.appendChild(row);
        });
        container.appendChild(wrapper);
    }

    renderCard(container: HTMLElement, data: any) {
        const cardData = data.data;
        if (!cardData) {
            container.innerHTML = '<div class="alert alert-info">Card view not available</div>';
            return;
        }
        const div = this._el("div", { className: "metric-card-display" });
        div.appendChild(this._el("div", {
            className: "metric-card-value",
            textContent: this.formatNumber(cardData.value),
        }));
        div.appendChild(this._el("div", {
            className: "metric-card-label",
            textContent: String(cardData.label ?? ""),
        }));
        container.appendChild(div);
    }

    // Plain stat tile: big value, optional secondary value, caption and trend.
    // The icon and title are already in the card header.
    renderStat(container: HTMLElement, data: any) {
        const stat = data.data;
        if (!stat || stat.value === null || stat.value === undefined) {
            container.appendChild(this._emptyEl());
            return;
        }

        const wrapper = this._el("div", { className: "metric-stat" });
        const row = this._el("div", { className: "metric-stat-row" });
        row.appendChild(this._el("span", {
            className: "metric-stat-value",
            textContent: typeof stat.value === "number" ? this.formatNumber(stat.value) : String(stat.value),
        }));

        const secondary = stat.secondary;
        if (secondary && secondary.value !== null && secondary.value !== undefined) {
            const sec = this._el("span", { className: "metric-stat-secondary" });
            if (secondary.icon) {
                sec.appendChild(this._el("i", { className: `${secondary.icon} metric-stat-secondary-icon` }));
            }
            sec.appendChild(this._el("span", {
                className: "metric-stat-secondary-value",
                textContent: String(secondary.value),
            }));
            if (secondary.suffix) {
                sec.appendChild(this._el("span", {
                    className: "metric-stat-secondary-suffix",
                    textContent: String(secondary.suffix),
                }));
            }
            row.appendChild(sec);
        }
        wrapper.appendChild(row);

        const hasCaption = Boolean(stat.caption);
        const trend = stat.trend;
        const hasTrend = Boolean(trend && trend.text);

        if (hasCaption || hasTrend) {
            const caption = this._el("div", { className: "metric-stat-caption" });

            if (hasCaption) {
                caption.appendChild(this._el("span", {
                    className: "metric-stat-caption-text",
                    textContent: String(stat.caption),
                }));
            }

            if (hasCaption && hasTrend) {
                const sep = this._el("span", { className: "metric-stat-sep", textContent: "·" });
                sep.setAttribute("aria-hidden", "true");
                caption.appendChild(sep);
            }

            if (hasTrend) {
                const dir =
                    trend.direction === "up" || trend.direction === "down" || trend.direction === "flat"
                        ? trend.direction
                        : "flat";
                const trendEl = this._el("span", {
                    className: `metric-stat-trend metric-stat-trend--${dir}`,
                });
                if (trend.icon) {
                    const icon = this._el("i", { className: String(trend.icon) });
                    icon.setAttribute("aria-hidden", "true");
                    trendEl.appendChild(icon);
                }
                trendEl.appendChild(this._el("span", { textContent: String(trend.text) }));
                caption.appendChild(trendEl);
            }

            wrapper.appendChild(caption);
        }
        container.appendChild(wrapper);
    }

    async switchVisualization(metricName: string, vizType: string, pill: HTMLElement) {
        const card = pill.closest<HTMLElement>(".metric-container");
        // Update pills only within this specific card
        card?.querySelectorAll<HTMLElement>(`.viz-pill[data-metric="${metricName}"]`).forEach((p) =>
            p.classList.remove("active")
        );
        pill.classList.add("active");
        await this.loadMetric(metricName, this._toVizType(vizType), false, card ?? undefined);
    }

    async refreshMetric(metricName: string, container?: HTMLElement) {
        const contentId = container?.dataset.contentId ?? metricName;
        await this.loadMetric(metricName, this.currentVizTypes[contentId] || this.defaultViz, true, container);
    }

    async refreshAllMetrics() {
        const containers = [...this.container.querySelectorAll<HTMLElement>(".metric-container")];
        if (containers.length) await this._loadBatch(containers, true);
    }

    shareMetric(metricName: string, btn: HTMLElement) {
        const card = btn.closest<HTMLElement>(".metric-container");
        const contentId = card?.dataset.contentId ?? metricName;
        const vizType = this.currentVizTypes[contentId] || this.defaultViz;
        const url = withFilters(ckan.url(`/better_stats/embed/${metricName}?viz=${encodeURIComponent(vizType)}`), card);
        navigator.clipboard.writeText(url).then(() => {
            const icon = btn.querySelector("i") as HTMLElement | null;
            if (icon) {
                icon.className = "fa fa-check fa-fw";
                setTimeout(() => { icon.className = "fa fa-link fa-fw"; }, 2000);
            }
        });
    }

    async _loadBatch(containers: HTMLElement[], refresh = false) {
        // The batch serves each metric's default filters; a card filtered to
        // something else is loaded on its own, with its filters.
        const filtered = containers.filter((c) => hasActiveFilters(c));
        const batched = containers.filter((c) => !filtered.includes(c));

        for (const c of filtered) {
            const contentId = c.dataset.contentId ?? c.dataset.metric!;
            // Not awaited: these load side by side with the batch.
            this.loadMetric(
                c.dataset.metric!,
                this.currentVizTypes[contentId] || this._toVizType(c.dataset.defaultViz),
                refresh,
                c,
            );
        }

        if (!batched.length) return;

        // Deduplicate by metric name; track all containers per name
        const nameToContainers = new Map<string, HTMLElement[]>();
        batched.forEach((c) => {
            const name = c.dataset.metric!;
            const bucket = nameToContainers.get(name) ?? [];
            bucket.push(c);
            nameToContainers.set(name, bucket);
        });

        const uniqueNames = [...nameToContainers.keys()];
        // A card reloaded on its own meanwhile (e.g. filtered) keeps that load.
        const startSeq = new Map(batched.map((c) => [c, this.loadSeq[c.dataset.contentId ?? c.dataset.metric!]]));

        if (refresh) {
            batched.forEach((c) => {
                const contentId = c.dataset.contentId ?? c.dataset.metric!;
                const el = document.getElementById(`metric-${contentId}`);
                if (el) el.innerHTML = this._skeletonHTML();
            });
        }

        const url = ckan.url(
            `/better_stats/metrics?names=${encodeURIComponent(uniqueNames.join(","))}${refresh ? "&refresh=true" : ""}`
        );

        try {
            const resp = await fetch(url);
            const batch = await resp.json();

            for (const [metricName, metricContainers] of nameToContainers) {
                const data = batch.metrics?.[metricName];
                const errorMsg = batch.errors?.[metricName];

                for (const c of metricContainers) {
                    const contentId = c.dataset.contentId ?? metricName;
                    const el = document.getElementById(`metric-${contentId}`);
                    if (!el || this.loadSeq[contentId] !== startSeq.get(c)) continue;

                    if (!data) {
                        this._setCaption(c, null);
                        el.replaceChildren(this._errorEl(metricName, errorMsg || "Not available"));
                        continue;
                    }

                    el.innerHTML = "";
                    this._setCaption(c, data.caption);
                    this.renderMetric(el, data, data.type, contentId);
                    this.currentVizTypes[contentId] = data.type;
                    this._updatePills(metricName, data.type, c);
                }

                if (data) {
                    this.loadTimes[metricName] = Date.now();
                    this._updateCacheAge(metricName);
                }
            }
        } catch (err) {
            // Batch failed — fall back to individual loads
            for (const [name, cs] of nameToContainers) {
                for (const c of cs) {
                    await this.loadMetric(name, this._toVizType(c.dataset.defaultViz), refresh, c);
                }
            }
        }
    }

    _isDark() {
        return this.container.dataset.bstatsTheme === "dark";
    }

    _startCacheAgeTimer() {
        setInterval(() => {
            Object.keys(this.loadTimes).forEach((name) => this._updateCacheAge(name));
        }, 60000);
    }

    _updateCacheAge(metricName: string) {
        const elements = this.container.querySelectorAll(`.metric-cache-age[data-metric="${metricName}"]`);
        if (!elements.length || !this.loadTimes[metricName]) return;
        const secs = Math.floor((Date.now() - this.loadTimes[metricName]) / 1000);
        const text =
            secs < 10 ? "Updated Just now" :
            secs < 3600 ? `Updated ${Math.floor(secs / 60) || 1}m ago` :
            `Updated ${Math.floor(secs / 3600)}h ago`;
        elements.forEach((el) => { el.textContent = text; });
    }

    _createChart(container: HTMLElement, chartData: any) {
        const holder = this._el("div", { className: "metric-chart" });
        container.appendChild(holder);

        if (chartData.tooltip?._htmlTooltip) {
            const template = chartData.tooltip.formatter as string;
            chartData.tooltip.formatter = (params: any) =>
                template.replace(/\{(\w+)\}/g, (_match, key) => {
                    const value =
                        key === "b" ? params.name :
                        key === "c" ? params.value :
                        params.data?.[key];
                    return this._escapeHtml(value ?? "");
                });
            delete chartData.tooltip._htmlTooltip;
        }

        const chart = echarts.init(holder, this._isDark() ? "dark" : "default");
        chart.setOption(chartData);
        chart._chartOptions = chartData;

        const observer = new ResizeObserver(() => chart.resize());
        observer.observe(holder);
        chart._bstatsResizeObserver = observer;

        return chart;
    }

    _disposeChart(chart: any) {
        chart?._bstatsResizeObserver?.disconnect();
        chart?.dispose();
    }

    _disposeChartById(id: string) {
        const existing = this.charts[id];
        if (!existing) return;
        (Array.isArray(existing) ? existing : [existing]).forEach((c) => this._disposeChart(c));
        delete this.charts[id];
    }

    _updatePills(metricName: string, vizType: string, card?: HTMLElement) {
        const scope: HTMLElement = card ?? this.container;
        scope.querySelectorAll<HTMLElement>(`.viz-pill[data-metric="${metricName}"]`).forEach((p) => {
            p.classList.toggle("active", p.dataset.type === vizType);
        });
    }

    _skeletonHTML() {
        return (
            '<div class="metric-skeleton">' +
            '  <div class="placeholder col-12"></div>' +
            "</div>"
        );
    }

    _isChartEmpty(chartData: any): boolean {
        if (!chartData) return true;
        if (chartData.type === "multi") {
            return !chartData.charts?.length ||
                chartData.charts.every((c: any) => this._isChartEmpty(c));
        }
        const series: any[] = chartData.series || [];
        if (!series.length) return true;
        return series.every((s: any) => !s.data || s.data.length === 0);
    }

    _emptyEl(): HTMLElement {
        const div = this._el("div", { className: "metric-empty" });
        div.appendChild(this._el("i", { className: "fa fa-inbox metric-empty-icon" }));
        div.appendChild(this._el("p", { textContent: "No data available" }));
        return div;
    }

    _unknownVizEl(vizType: string): HTMLElement {
        const div = this._el("div", { className: "metric-empty" });
        div.appendChild(this._el("i", { className: "fa fa-question-circle metric-empty-icon" }));
        div.appendChild(this._el("p", { textContent: `No renderer registered for "${vizType}"` }));
        return div;
    }

    _errorEl(metricName: string, message: string): HTMLElement {
        const div = this._el("div", { className: "metric-error" });
        div.appendChild(this._el("i", { className: "fa fa-exclamation-triangle metric-error-icon" }));
        div.appendChild(this._el("p", {
            className: "mb-1",
            textContent: message || "Could not load metric",
        }));
        const btn = this._el("button", {
            className: "btn btn-sm btn-outline-secondary retry-btn",
            textContent: "Retry",
        });
        btn.dataset.metric = metricName;
        div.appendChild(btn);
        return div;
    }

    _el<K extends keyof HTMLElementTagNameMap>(tag: K, props: Partial<HTMLElementTagNameMap[K]> = {}): HTMLElementTagNameMap[K] {
        return Object.assign(document.createElement(tag), props);
    }

    _escapeHtml(value: unknown): string {
        return String(value ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    formatNumber(num: number) {
        if (num >= 1e6) return (num / 1e6).toFixed(1) + "M";
        if (num >= 1e3) return (num / 1e3).toFixed(1) + "K";
        return String(num);
    }
}
