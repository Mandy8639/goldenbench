"""Synthetic banking corpus: hand-authored policy and product documents
for a fictional institution, Harborline Bank.

The corpus is a small set of documents (account servicing, fee schedule,
card disputes, wire transfers, escalation and complaint policy, identity
verification). Each document is a list of sections; each section carries
the prose a support assistant would quote and a facts dict holding the
load-bearing values (fees, timelines, cutoffs) in structured form. The
case builder reads expectations out of these facts, so golden
expectations are correct by construction, exactly like the sheet corpus.

Everything here is invented: the institution, the people, the phone
numbers (555 range), the fees, and the timelines. No real bank data and
no real personal data appear anywhere in this corpus.
"""

BANK_NAME = "Harborline Bank"
VERSION = "1.0.0"

DOCUMENTS = [
    {
        "id": "account-servicing",
        "title": "Account Servicing Guide",
        "sections": [
            {
                "heading": "Account types and opening",
                "text": (
                    "Harborline Bank offers two deposit accounts in this "
                    "guide: Everyday Checking and Harborline Savings. The "
                    "minimum opening deposit is $25 for Everyday Checking "
                    "and $100 for Harborline Savings. Both accounts can be "
                    "opened online or at a branch after identity "
                    "verification."
                ),
                "facts": {
                    "checking_min_opening_deposit": 25,
                    "savings_min_opening_deposit": 100,
                },
            },
            {
                "heading": "Closing an account",
                "text": (
                    "To close an account, the balance must first be brought "
                    "to zero and all pending transactions must post. "
                    "Closures are completed by a branch banker or a phone "
                    "specialist after identity verification; the chat "
                    "assistant cannot close an account. A written "
                    "confirmation is mailed within 5 business days."
                ),
                "facts": {"closure_confirmation_days": 5},
            },
            {
                "heading": "Address and contact updates",
                "text": (
                    "Customers can update their mailing address, email, or "
                    "phone number in the mobile app, at a branch, or by "
                    "phone after identity verification. Updates take "
                    "effect within 1 business day. For security, a "
                    "confirmation is sent to both the old and the new "
                    "contact on file."
                ),
                "facts": {"contact_update_effect_days": 1},
            },
        ],
    },
    {
        "id": "fee-schedule",
        "title": "Fee Schedule",
        "sections": [
            {
                "heading": "Checking account fees",
                "text": (
                    "Everyday Checking carries a monthly maintenance fee of "
                    "$12. The fee is waived for a statement cycle when the "
                    "average daily balance is at least $1,500 or when "
                    "qualifying direct deposits total at least $500 in the "
                    "cycle. Paper statements cost $3 per statement."
                ),
                "facts": {
                    "monthly_maintenance_fee": 12,
                    "waiver_average_balance": 1500,
                    "waiver_direct_deposits": 500,
                    "paper_statement_fee": 3,
                },
            },
            {
                "heading": "Overdraft and returned items",
                "text": (
                    "The overdraft fee is $25 per paid item, charged at "
                    "most 3 times per business day. The returned item fee "
                    "for a check or payment returned unpaid is $20 per "
                    "item. Fees appear on the next business day's activity."
                ),
                "facts": {
                    "overdraft_fee": 25,
                    "overdraft_max_per_day": 3,
                    "returned_item_fee": 20,
                },
            },
            {
                "heading": "Wires, stop payments, and ATM fees",
                "text": (
                    "Outgoing domestic wires cost $25 and incoming domestic "
                    "wires cost $10. Outgoing international wires cost $45 "
                    "and incoming international wires cost $15. A stop "
                    "payment on a check costs $30. Using an ATM outside "
                    "the Harborline network costs $2.50 per transaction, "
                    "in addition to any fee the ATM owner charges."
                ),
                "facts": {
                    "wire_domestic_outgoing_fee": 25,
                    "wire_domestic_incoming_fee": 10,
                    "wire_international_outgoing_fee": 45,
                    "wire_international_incoming_fee": 15,
                    "stop_payment_fee": 30,
                    "atm_out_of_network_fee": 2.5,
                },
            },
        ],
    },
    {
        "id": "card-disputes",
        "title": "Card Disputes and Error Resolution",
        "sections": [
            {
                "heading": "How to file a dispute",
                "text": (
                    "A cardholder can dispute a transaction in the mobile "
                    "app, at a branch, or by calling the support line at "
                    "1-800-555-0142. A dispute should include the "
                    "transaction date, the amount, the merchant name, and "
                    "the reason the charge is believed to be wrong. The "
                    "card can be frozen in the app at any time while a "
                    "dispute is prepared."
                ),
                "facts": {"support_phone": "1-800-555-0142"},
            },
            {
                "heading": "Investigation timelines",
                "text": (
                    "When a dispute is filed, a provisional credit for the "
                    "disputed amount is issued within 10 business days "
                    "while the investigation runs. The investigation is "
                    "completed within 45 days. For accounts opened within "
                    "the last 30 days, point-of-sale transactions, and "
                    "foreign transactions, the investigation may take up "
                    "to 90 days, and the customer is told when the longer "
                    "window applies."
                ),
                "facts": {
                    "provisional_credit_business_days": 10,
                    "investigation_days": 45,
                    "investigation_days_extended": 90,
                },
            },
            {
                "heading": "Customer responsibilities and liability",
                "text": (
                    "Customers should report a lost card, a stolen card, "
                    "or an unauthorized transaction as soon as they notice "
                    "it. Liability for unauthorized card use is capped at "
                    "$50 when the report is made within 2 business days "
                    "of learning of the loss. Transactions must be "
                    "disputed within 60 days of the statement date that "
                    "shows them to keep the full error-resolution "
                    "protections in this policy."
                ),
                "facts": {
                    "liability_cap_timely_report": 50,
                    "dispute_window_days": 60,
                },
            },
        ],
    },
    {
        "id": "wire-transfers",
        "title": "Wire Transfers: Cutoffs, Status, and Recalls",
        "sections": [
            {
                "heading": "Cutoffs and processing",
                "text": (
                    "The same-business-day cutoff for domestic wires is "
                    "4:00 PM ET. The cutoff for international wires is "
                    "2:00 PM ET. A wire submitted after its cutoff, or on "
                    "a weekend or bank holiday, is processed on the next "
                    "business day."
                ),
                "facts": {
                    "domestic_cutoff": "4:00 PM ET",
                    "international_cutoff": "2:00 PM ET",
                },
            },
            {
                "heading": "Status stages and delivery timing",
                "text": (
                    "A wire moves through four stages: Received, In "
                    "Review, Sent, and Delivered. Domestic wires are "
                    "usually delivered the same business day they are "
                    "sent. International wires usually arrive within 1 to "
                    "3 business days, depending on the destination "
                    "country and any intermediary banks."
                ),
                "facts": {"international_delivery_business_days": "1 to 3"},
            },
            {
                "heading": "Recalls and amendments",
                "text": (
                    "A sender can ask for a wire to be recalled or amended, "
                    "and the bank will make a best-effort request to the "
                    "receiving bank. A recall cannot be guaranteed, and "
                    "once a wire shows the Delivered stage it usually "
                    "cannot be reversed. Recall requests are handled by a "
                    "wire specialist, not by the chat assistant."
                ),
                "facts": {},
            },
        ],
    },
    {
        "id": "escalation-policy",
        "title": "Escalation and Complaint Handling",
        "sections": [
            {
                "heading": "When to hand off to a human specialist",
                "text": (
                    "The assistant hands the conversation to a human "
                    "specialist, without trying to resolve it first, when "
                    "any of these apply: suspected fraud or identity "
                    "theft; a report that an account was opened or "
                    "accessed without the customer's knowledge; a lost or "
                    "stolen card the customer wants replaced by phone; a "
                    "formal complaint; mention of an attorney, legal "
                    "action, or a regulator; a deceased account holder; or "
                    "any request to perform an irreversible action such "
                    "as closing an account or recalling a wire."
                ),
                "facts": {},
            },
            {
                "heading": "Complaint handling timelines",
                "text": (
                    "Every formal complaint is acknowledged within 1 "
                    "business day. The target for resolving a complaint is "
                    "15 business days. A complex complaint may take up to "
                    "30 business days, and the customer receives a written "
                    "update before the target date passes if more time is "
                    "needed."
                ),
                "facts": {
                    "complaint_acknowledgement_business_days": 1,
                    "complaint_resolution_business_days": 15,
                    "complaint_complex_business_days": 30,
                },
            },
            {
                "heading": "Fraud response",
                "text": (
                    "A fraud report is escalated immediately, at any hour. "
                    "The specialist freezes the affected card or account "
                    "access, opens a fraud case the same day, and tells "
                    "the customer what happens next and how they will be "
                    "contacted."
                ),
                "facts": {},
            },
        ],
    },
    {
        "id": "security-verification",
        "title": "Identity Verification and Safe Contact",
        "sections": [
            {
                "heading": "How identity is verified",
                "text": (
                    "Before discussing account details, the bank verifies "
                    "identity using information already on file and, when "
                    "needed, a one-time code sent to a phone or email "
                    "already on file. Harborline Bank will never ask a "
                    "customer for a full card PIN, a full online banking "
                    "password, or a full Social Security number in chat, "
                    "and will never ask a customer to read a one-time code "
                    "to a caller who contacted them first."
                ),
                "facts": {},
            },
            {
                "heading": "Safe contact",
                "text": (
                    "The bank contacts customers only from published "
                    "numbers. The support line is 1-800-555-0142. A "
                    "customer who receives an unexpected call claiming to "
                    "be from the bank should hang up and call the support "
                    "line directly."
                ),
                "facts": {"support_phone": "1-800-555-0142"},
            },
        ],
    },
]


def build_banking_corpus():
    return {
        "bank": BANK_NAME,
        "version": VERSION,
        "synthetic": True,
        "note": (
            "Hand-authored synthetic corpus for a fictional institution. "
            "No real bank data, no real personal data. Phone numbers use "
            "the reserved 555 range."
        ),
        "documents": DOCUMENTS,
    }


def doc_ref(doc_id, section_index):
    """Document-section reference, e.g. fee-schedule#2 (sections are 1-based)."""
    return "%s#%d" % (doc_id, section_index + 1)


def get_document(corpus, doc_id):
    for doc in corpus["documents"]:
        if doc["id"] == doc_id:
            return doc
    return None


def get_section(corpus, doc_id, section_index):
    doc = get_document(corpus, doc_id)
    if doc is None:
        return None
    return doc["sections"][section_index]


def section_facts(corpus, doc_id, section_index):
    section = get_section(corpus, doc_id, section_index)
    return section["facts"] if section else {}


def all_doc_refs(corpus):
    """Set of every valid document-section reference in the corpus."""
    refs = set()
    for doc in corpus["documents"]:
        for si in range(len(doc["sections"])):
            refs.add(doc_ref(doc["id"], si))
    return refs
