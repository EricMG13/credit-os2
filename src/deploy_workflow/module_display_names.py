"""The reader names of the modules, by code and by pathway: the one list that `credit_os_chips`
re-exports and that the prose checks read (a layer below the delivery code)."""

# Display names of the modules, matching `MODULE_NAMES` in web/src/pages/connected/api.ts
# (a test compares them). Decision 11 of 2026-11-12: a module is named in prose by this
# name, never by its code, and the launcher sends the list so the model does not invent names.
MODULE_NAMES = {
    "CP-0": "Source readiness",
    "CP-1A": "Business & governance",
    "CP-DR": "Research questions",
    "CP-NEWS": "Issuer news",
    "CP-1": "Financial foundation",
    "CP-1B": "Earnings changes",
    "CP-L10": "Short credit snapshot",
    "CP-1D": "Earnings quality",
    "CP-1C": "Peer benchmark",
    "CP-2D": "Liquidity",
    "CP-3C": "Refinancing & LME",
    "CP-2": "Fundamental credit",
    "CP-2A": "Downside",
    "CP-2G": "Forward credit model",
    "CP-2E": "Rates, FX & hedging",
    "CP-2H": "Ratings & triggers",
    "CP-4": "Legal & covenants",
    "CP-4A": "Covenant capacity",
    "CP-4B": "Structural priority",
    "CP-4D": "Intercreditor control",
    "CP-4C": "Recovery & fulcrum",
    "CP-3": "Security selection",
    "CP-3D": "Market-implied risk",
    "CP-6": "Committee decision",
    "CP-5": "Evidence validation",
    "CP-8": "Changes since the last run",
    "CP-MODEL": "Cash flow model",
}

# The reader name of a module in one pathway where it differs (owner, 2026-11-25, ruling R12):
# CP-L10 writes the five screens of the credit screening, not a short snapshot. Every other
# pathway, and the pinned list above, keep MODULE_NAMES.
PATHWAY_MODULE_NAMES: dict[str, dict[str, str]] = {
    "credit_screening": {"CP-L10": "Credit screening"},
}
