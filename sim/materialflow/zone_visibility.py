"""Goal 2 M1e-a: which bodies a zone sensor of the native line can see at all (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md).

Bodies beyond the line's boundaries are invisible to every zone sensor:
- revision 6: the supplier's parked stock (owned by the supplier, not in transit) is beyond the entry boundary;
- revision 12: a body collected at the boundary (in the driver's boundary_removals) is parked beyond the dock end.
The local stop indication uses the same open overlap test as presence. No Isaac import."""


def beyond_boundary(item, custody, *, supplier=None, removed=()):
    """True when no zone sensor sees `item`. `custody` is the observer's record ({'owner', 'in_transit', ...});
    `supplier` is the supplier owner name when boundary supply is active, else None."""
    if supplier is not None and custody['owner'] == supplier and custody['in_transit'] is None:
        return True  # M1e-a revision 6
    return item in removed  # M1e-a revision 12


def sensed(items, custody, *, supplier=None, removed=()):
    """The subset of `items` (item id -> native row) that the zone sensors may see. `custody` (item id -> observer
    record) is read only when `supplier` is given."""
    return {item: row for item, row in items.items()
            if not beyond_boundary(item, custody[item] if supplier is not None else None, supplier=supplier, removed=removed)}


def overlaps_zone(low, high, start, end):
    """An interval touching only the end face contributes no local occupancy."""
    return high > start and low < end
