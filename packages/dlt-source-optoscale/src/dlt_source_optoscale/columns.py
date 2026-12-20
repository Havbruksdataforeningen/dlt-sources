"""Which fields are decimals. Every other type is left to dlt to infer.

JSON has one number type, and dlt types a column by the first value it sees: after a weight of `8`, every
`8.2` would land in a second column, `weight__v_double`. The source gives these names to dlt as a preferred
type, which holds in every table.
"""

DECIMALS = """
    temperature growth weight_estimated weight confidence_weight relative_growth_index specific_growth_rate
    condition_factor coefficient_variation adult_female mobile caligus_elongatus min_depth max_depth average_depth
    roll_last pitch_last depth_last bleeding_loss gutting_waste starvation_loss harvested_weight round_weight
    starvation_weight living_weight cv gutting_waste_percentage superior_harvested_weight downgraded_harvested_weight
    superior_share_percentage estimated_downgrade_percentage estimated_wound_downgrade_percentage
    estimated_maturity_downgrade_percentage estimated_spine_deformity_downgrade_percentage
""".split()  # noqa: SIM905 — a list literal is a line per name
