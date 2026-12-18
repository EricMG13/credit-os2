"""Frozen test data and a test-only resolver for signed claims."""

from deploy_workflow.iq.claims import Accepted, PinnedRun, Sourced, SourceRow

PIN = PinnedRun("run-p-2025", "d" * 64)
OTHER = PinnedRun("run-p-2024", "e" * 64)
SIGNER = 7
J1 = (
    "Management has been candid with lenders and the sponsor remains supportive. "
    "We think refinancing risk is manageable."
)
A1 = Accepted("a1", "Sponsor support is firm", 7)
PINNED_FIELDS = {
    "r1": ("Example P", "gross leverage", "FY2025", "x", "6.2"),
    "r2": ("Example P", "net leverage", "FY2025", "x", "5.1"),
    "r3": ("Example P", "gross leverage", "FY2024", "x", "3.1"),
    "r4": ("Example Q", "gross leverage", "FY2024", "x", "3.1"),
    "r6": ("Example P", "revenue", "FY2025", "USD millions", "100"),
    "r7": ("Example P", "revenue", "FY2024", "USD millions", "40"),
    "r8": ("Example P", "interest cover", "FY2025", "x", "6"),
    "r9": ("Example P", "gross leverage", "FY2023", "x", "0"),
    "r10": ("Example P", "gross leverage", "FY2022", "x", "0"),
    "r11": ("Example P", "gross leverage", "FY2021", "x", "n/a"),
    "r12": ("Example P", "gross leverage", "FY2020", "times", "2.9"),
    "r13": ("Example P", "revenue", "FY2023", "USD millions", "30"),
    "r14": ("Example P", "gross leverage", "1H25", "x", "4.0"),
    "r15": ("Example P", "revenue", "FY2026", "USD millions", "12.5"),
    "r16": ("Example P", "revenue", "FY2019", "USD millions", "999999999999999.999999999999"),
    "r17": ("Example P", "revenue", "FY2018", "USD millions", "0.000000000001"),
}
ROWS = {
    address: SourceRow(PIN.run_id, PIN.digest, *fields) for address, fields in PINNED_FIELDS.items()
}
ROWS["r5"] = SourceRow(OTHER.run_id, OTHER.digest, *PINNED_FIELDS["r1"])
C = {
    "c" + address[1:]: Sourced(
        "c" + address[1:], PIN, address, row.issuer, row.metric, row.period, row.unit, row.value
    )
    for address, row in ROWS.items()
}


class Resolver:
    def __init__(self, rows=ROWS):
        self.rows = rows
        self.calls = []

    def row(self, run, address):
        self.calls.append((run, address))
        return self.rows.get(address)
