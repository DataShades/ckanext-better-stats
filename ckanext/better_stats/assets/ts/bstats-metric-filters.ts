// Per-card metric filters.
//
// A metric that declares filters gets one `.metric-filter` dropdown per filter
// in its card, holding the selected value in `data-value` and the filter's
// default in `data-default`. The selection travels to the server as
// `filter.<name>=<value>` query args on every request made for that card
// (data, export, embed/share link, expand). Default values are left out so
// URLs stay short and the default view shares the batch request.

/** Return the query args of the card's non-default filter values. */
export function filterParams(card: Element | null | undefined): URLSearchParams {
    const params = new URLSearchParams();

    card?.querySelectorAll<HTMLElement>(".metric-filter").forEach((el) => {
        const value = el.dataset.value ?? "";
        if (value !== (el.dataset.default ?? "")) {
            params.set(`filter.${el.dataset.filter}`, value);
        }
    });

    return params;
}

/** Return true if any filter of the card is set to a non-default value. */
export function hasActiveFilters(card: Element | null | undefined): boolean {
    return filterParams(card).toString() !== "";
}

/** Append the card's filter query args to *url*. */
export function withFilters(url: string, card: Element | null | undefined): string {
    const query = filterParams(card).toString();
    if (!query) return url;
    return url + (url.includes("?") ? "&" : "?") + query;
}

/**
 * Mark *option* as the selected value of its filter dropdown.
 *
 * Returns the card the filter belongs to, or `null` when the value did not
 * change.
 */
export function selectFilterOption(option: HTMLElement): HTMLElement | null {
    const filter = option.closest<HTMLElement>(".metric-filter");
    const value = option.dataset.value ?? "";
    if (!filter || filter.dataset.value === value) return null;

    filter.dataset.value = value;

    const current = filter.querySelector(".metric-filter-current");
    if (current) current.textContent = option.textContent?.trim() ?? "";

    filter.querySelectorAll<HTMLElement>(".metric-filter-option").forEach((el) => {
        const active = el === option;
        el.classList.toggle("active", active);
        if (active) {
            el.setAttribute("aria-current", "true");
        } else {
            el.removeAttribute("aria-current");
        }
    });

    return filter.closest<HTMLElement>(".metric-container");
}
