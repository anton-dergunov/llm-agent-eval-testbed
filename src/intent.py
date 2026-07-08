from enum import Enum


class Intent(str, Enum):
    FREEZE_CARD = "freeze_card"
    DISPUTE = "dispute"
    FEE_INFO = "fee_info"
    TRANSFER_STATUS = "transfer_status"
    OTHER = "other"


KNOWN_CATEGORIES = {i.value for i in Intent}

# Which flow (scenario directory / eval grouping) each intent belongs to.
# fee_info and transfer_status route to a human for now (see router.py) -
# their dedicated flows land in later phases (RAG knowledge base, read-only
# status lookup) - but the mapping is already here so scenario data can
# reference "flow" and have it resolve to an expected intent without a
# second hand-maintained table.
FLOW_TO_INTENT = {
    "freeze": Intent.FREEZE_CARD,
    "dispute": Intent.DISPUTE,
    "fee": Intent.FEE_INFO,
    "status": Intent.TRANSFER_STATUS,
    "oos": Intent.OTHER,
}
