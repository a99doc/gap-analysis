"""Generate a FICTIONAL Enhanced Customer Due Diligence policy PDF for gap-analysis testing.

The policy is written against MLRs 2017 regs 33-35 with known, deliberately planted gaps. The
answer key (which MLR requirements the policy covers, covers partly, gets wrong or omits) is written
separately so the PDF itself gives nothing away.

Outputs (test_data/):
  KRB_EDD_Policy_v3.2.pdf          the policy
  KRB_EDD_Policy_answer_key.json   expected gap-analysis findings, by MLR citation
"""

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test_data"
PDF_PATH = OUT / "KRB_EDD_Policy_v3.2.pdf"
KEY_PATH = OUT / "KRB_EDD_Policy_answer_key.json"

FIRM = "Kestrel Ridge Bank Limited"
TITLE = "Enhanced Customer Due Diligence Policy"
VERSION = "3.2"

# --------------------------------------------------------------------------- styles

ss = getSampleStyleSheet()
NAVY = colors.HexColor("#1F3A5F")
GREY = colors.HexColor("#5A6470")
RULE = colors.HexColor("#C9D1DB")
SHADE = colors.HexColor("#EEF2F6")

S = {
    "cover_firm": ParagraphStyle("cf", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=13,
                                 textColor=GREY, alignment=TA_CENTER, spaceAfter=6),
    "cover_title": ParagraphStyle("ct", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=24,
                                  leading=30, textColor=NAVY, alignment=TA_CENTER, spaceAfter=10),
    "cover_sub": ParagraphStyle("cs", parent=ss["Normal"], fontSize=11, textColor=GREY,
                                alignment=TA_CENTER),
    "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=14,
                         leading=18, textColor=NAVY, spaceBefore=14, spaceAfter=6, keepWithNext=1),
    "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=11,
                         leading=14, textColor=NAVY, spaceBefore=8, spaceAfter=4, keepWithNext=1),
    "body": ParagraphStyle("body", parent=ss["Normal"], fontName="Helvetica", fontSize=9.5,
                           leading=13.5, spaceAfter=5),
    "num": ParagraphStyle("num", parent=ss["Normal"], fontName="Helvetica", fontSize=9.5,
                          leading=13.5, leftIndent=30, firstLineIndent=-30, spaceAfter=5),
    "bullet": ParagraphStyle("bullet", parent=ss["Normal"], fontName="Helvetica", fontSize=9.5,
                             leading=13.5, leftIndent=48, firstLineIndent=-14, spaceAfter=3),
    "cell": ParagraphStyle("cell", parent=ss["Normal"], fontName="Helvetica", fontSize=8.5, leading=11),
    "cellb": ParagraphStyle("cellb", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=8.5,
                            leading=11, textColor=colors.white),
}

story: list = []


def h1(t): story.append(Paragraph(t, S["h1"]))
def h2(t): story.append(Paragraph(t, S["h2"]))
def p(t): story.append(Paragraph(t, S["body"]))
def n(ref, t): story.append(Paragraph(f"<b>{ref}</b>&nbsp;&nbsp;{t}", S["num"]))


def bullets(items, style="letters"):
    for i, t in enumerate(items):
        mark = f"({chr(97 + i)})" if style == "letters" else "-"
        story.append(Paragraph(f"{mark}&nbsp;&nbsp;{t}", S["bullet"]))
    story.append(Spacer(1, 3))


def table(rows, widths, header=True):
    data = [[Paragraph(c, S["cellb"] if (header and r == 0) else S["cell"]) for c in row]
            for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY)]
        style += [("BACKGROUND", (0, r), (-1, r), SHADE) for r in range(2, len(rows), 2)]
    t.setStyle(TableStyle(style))
    story.append(t)
    story.append(Spacer(1, 8))


# --------------------------------------------------------------------------- the policy

# Cover
story += [Spacer(1, 70 * mm), Paragraph(FIRM, S["cover_firm"]), Paragraph(TITLE, S["cover_title"]),
          Paragraph(f"Version {VERSION} &nbsp;|&nbsp; Effective 1 March 2026", S["cover_sub"]),
          Spacer(1, 4), Paragraph("Classification: Internal", S["cover_sub"]), Spacer(1, 40 * mm)]
table([
    ["Policy owner", "Money Laundering Reporting Officer (MLRO)"],
    ["Approved by", "Board Risk Committee, 18 February 2026"],
    ["Next review due", "February 2027"],
    ["Applies to", "All business lines, staff and contractors of Kestrel Ridge Bank Limited"],
    ["Related documents", "Financial Crime Policy; Customer Due Diligence Policy; Customer Risk "
                          "Assessment Methodology; Transaction Monitoring Standard; Sanctions Policy"],
], [45 * mm, 115 * mm], header=False)
story.append(PageBreak())

# Version history
h1("Document control")
table([
    ["Version", "Date", "Summary of changes", "Author"],
    ["2.0", "June 2022", "Full rewrite following firm-wide risk assessment", "Financial Crime Compliance"],
    ["3.0", "March 2024", "Domestic PEP approach updated; approval matrix revised", "Financial Crime Compliance"],
    ["3.1", "April 2025", "Correspondent banking section expanded", "Financial Crime Compliance"],
    ["3.2", "February 2026", "Annual review; minor drafting changes; Appendix A checklist added", "MLRO"],
], [18 * mm, 25 * mm, 87 * mm, 40 * mm])

h1("Contents")
for line in ["1. Purpose and scope", "2. Regulatory framework", "3. Definitions",
             "4. Roles and responsibilities", "5. When enhanced due diligence must be applied",
             "6. Enhanced due diligence measures", "7. Specific enhanced due diligence situations",
             "8. Approvals and escalation", "9. Ongoing monitoring and periodic review",
             "10. Declining and exiting relationships", "11. Record keeping", "12. Training",
             "13. Policy governance", "Appendix A: EDD checklist", "Appendix B: Higher-risk factors"]:
    story.append(Paragraph(line, S["body"]))
story.append(PageBreak())

# 1
h1("1. Purpose and scope")
n("1.1", "This Policy sets out the minimum standards Kestrel Ridge Bank Limited (the “Bank”) applies "
         "when a customer relationship or transaction presents a higher risk of money laundering or "
         "terrorist financing and enhanced customer due diligence (“EDD”) is required.")
n("1.2", "EDD is applied in addition to, and not instead of, the customer due diligence (“CDD”) "
         "measures set out in the Bank's Customer Due Diligence Policy.")
n("1.3", "This Policy applies to all customers of the Bank's Retail, Private Banking, Commercial "
         "Banking and Transaction Banking divisions, including respondent institutions to which the "
         "Bank provides correspondent services.")
n("1.4", "The Bank does not provide life insurance or other long-term insurance products. "
         "Requirements relating to the beneficiaries of life insurance policies therefore do not apply "
         "to the Bank and are outside the scope of this Policy.")
n("1.5", "Compliance with this Policy is mandatory. Any deviation requires a documented dispensation "
         "approved by the MLRO.")

# 2
h1("2. Regulatory framework")
n("2.1", "This Policy is designed to meet the Bank's obligations under:")
bullets(["the Money Laundering, Terrorist Financing and Transfer of Funds (Information on the Payer) "
         "Regulations 2017 (the “MLRs”), in particular regulations 33 to 35;",
         "the Proceeds of Crime Act 2002 and the Terrorism Act 2000;",
         "the FCA Handbook, including SYSC 6.3; and",
         "guidance issued by the Joint Money Laundering Steering Group (“JMLSG”) and the FCA's "
         "guidance on the treatment of politically exposed persons."], "bullets")

# 3
h1("3. Definitions")
table([
    ["Term", "Meaning"],
    ["Beneficial owner", "Has the meaning given in regulations 5 and 6 of the MLRs."],
    ["Business-Wide Risk Assessment (BWRA)", "The Bank's assessment of the money laundering and "
     "terrorist financing risks to which its business is subject, maintained by Financial Crime Compliance."],
    ["Customer Risk Assessment (CRA)", "The risk rating (Low, Medium or High) assigned to each "
     "customer under the Customer Risk Assessment Methodology."],
    ["High-risk third country", "A country identified by the European Commission as a high-risk "
     "third country in Commission Delegated Regulation (EU) 2016/1675, as amended."],
    ["Politically exposed person (PEP)", "An individual entrusted with prominent public functions, "
     "other than as a middle-ranking or more junior official, as described in section 7.3."],
    ["Family member", "The spouse or civil partner of a PEP; the children of a PEP and their spouses or "
     "civil partners; and the parents of a PEP."],
    ["Domestic PEP", "A PEP entrusted with prominent public functions by the United Kingdom."],
    ["Respondent", "A credit or financial institution to which the Bank provides correspondent services."],
    ["Senior Management", "An officer or employee of the Bank with sufficient knowledge of the Bank's "
     "money laundering and terrorist financing risk exposure, and sufficient authority, to take "
     "decisions affecting that exposure. The individuals designated for EDD approvals are listed in section 8."],
    ["Shell bank", "A credit or financial institution incorporated in a jurisdiction in which it has no "
     "physical presence involving meaningful decision-making and management, and which is not part of "
     "a regulated financial group."],
    ["Source of funds (SoF)", "The origin of the particular funds or assets involved in the business "
     "relationship or transaction."],
    ["Source of wealth (SoW)", "The origin of the customer's total body of wealth."],
], [50 * mm, 120 * mm])

# 4
h1("4. Roles and responsibilities")
n("4.1", "<b>Board Risk Committee</b> approves this Policy and receives quarterly management "
         "information on EDD relationships, approvals and overdue reviews.")
n("4.2", "<b>MLRO</b> owns this Policy, oversees its implementation, and approves dispensations.")
n("4.3", "<b>Relationship Managers</b> (first line) identify EDD triggers, gather EDD information and "
         "documentation, and prepare the EDD file for approval.")
n("4.4", "<b>Financial Crime Compliance</b> (second line) reviews every EDD file before approval, "
         "provides challenge, and performs quality assurance testing on a sample of EDD files each quarter.")
n("4.5", "<b>Internal Audit</b> (third line) provides independent assurance on the design and "
         "operating effectiveness of EDD controls.")

# 5 — triggers
h1("5. When enhanced due diligence must be applied")
n("5.1", "Relationship Managers must apply EDD measures and enhanced ongoing monitoring, in addition to "
         "standard CDD, in each of the situations described in sections 5.2 to 5.7.")
h2("5.2 High risk identified through risk assessment")
n("5.2.1", "Where a customer is rated High under the Customer Risk Assessment Methodology, or where the "
           "Business-Wide Risk Assessment identifies the customer's sector, product or delivery channel "
           "as presenting a high risk of money laundering or terrorist financing.")
h2("5.3 High-risk third countries")
n("5.3.1", "Where the Bank has, or proposes to have, a business relationship with a person established "
           "in a high-risk third country, or undertakes any transaction subject to CDD in which either "
           "party is established in a high-risk third country.")
n("5.3.2", "A person is established in a country if: (a) for a legal person, it is incorporated in, or "
           "has its principal place of business in, that country (or, for a credit or financial "
           "institution, its principal regulatory authority is in that country); or (b) for an "
           "individual, they are resident in that country. Being born in a country is not, by itself, "
           "being established there.")
n("5.3.3", "Section 5.3.1 does not apply to a customer that is a branch or majority-owned subsidiary of "
           "an entity established in a third country where: the parent entity is subject to, and "
           "supervised for compliance with, AML requirements equivalent to those in the UK; the branch "
           "or subsidiary complies fully with the group's policies and procedures; and Financial Crime "
           "Compliance, applying a risk-based approach, does not consider EDD necessary. The reasons "
           "must be recorded.")
h2("5.4 Correspondent relationships")
n("5.4.1", "Where the Bank has, or proposes to have, a correspondent relationship involving the "
           "execution of payments with a credit or financial institution from outside the United Kingdom.")
h2("5.5 Politically exposed persons")
n("5.5.1", "Where the Bank determines that a customer or potential customer, or the beneficial owner of a "
           "customer, is a PEP or a family member of a PEP.")
h2("5.6 Complex or unusual transactions")
n("5.6.1", "Where a transaction is unusually complex or unusually large, given the nature of the "
           "transaction, or where there is an unusual pattern of transactions.")
h2("5.7 Other higher-risk situations")
n("5.7.1", "In any other case which, by its nature, can present a higher risk of money laundering or "
           "terrorist financing, having regard to the risk factors in Appendix B.")

# 6 — measures
h1("6. Enhanced due diligence measures")
h2("6.1 Minimum EDD measures")
n("6.1.1", "In every case where EDD applies, the Relationship Manager must:")
bullets(["obtain additional information on the customer and on the customer's beneficial owner(s);",
         "obtain additional information on the intended nature of the business relationship;",
         "establish the source of funds and, for relationships rated High, the source of wealth;",
         "obtain Senior Management approval in accordance with section 8; and",
         "place the relationship under enhanced ongoing monitoring (see section 9)."])
h2("6.2 Additional measures")
n("6.2.1", "Depending on the risks in the particular case, the Bank will also, where appropriate:")
bullets(["seek additional independent, reliable sources to verify the information provided;",
         "take additional steps to understand the background, ownership and financial situation of the "
         "customer and of other parties to the transaction;",
         "take further steps to be satisfied that the transaction is consistent with the purpose and "
         "intended nature of the business relationship; and",
         "increase the monitoring of the business relationship, including greater scrutiny of transactions."])
h2("6.3 Assessing risk factors")
n("6.3.1", "When assessing whether there is a high risk of money laundering or terrorist financing, and "
           "the extent of EDD measures required, staff must take account of the customer, product, "
           "service, transaction, delivery channel and geographical risk factors set out in Appendix B.")
n("6.3.2", "The presence of one or more risk factors does not always mean that the risk is high. Staff "
           "must consider the factors together and record the reasons for their conclusion.")

# 7 — specific situations
h1("7. Specific enhanced due diligence situations")
h2("7.1 High-risk third countries")
n("7.1.1", "Where section 5.3 applies, EDD must include:")
bullets(["obtaining additional information on the customer and on the customer's beneficial owner;",
         "obtaining additional information on the intended nature of the business relationship;",
         "obtaining information on the source of funds and source of wealth of the customer and of the "
         "customer's beneficial owner;",
         "obtaining Senior Management approval for establishing or continuing the business relationship; and",
         "conducting enhanced monitoring of the relationship by increasing the number and timing of "
         "controls applied and selecting patterns of transactions that need further examination."])
n("7.1.2", "Financial Crime Compliance will circulate updates to the list of high-risk third countries to "
           "all business lines within five working days of publication.")

h2("7.2 Correspondent relationships")
n("7.2.1", "Before establishing a correspondent relationship with a respondent from outside the United "
           "Kingdom, and in addition to the measures in section 6, the Bank must:")
bullets(["gather sufficient information about the respondent to understand fully the nature of its business;",
         "determine from publicly available information from credible sources the reputation of the "
         "respondent and the quality of supervision to which it is subject;",
         "assess the respondent's anti-money laundering and counter-terrorist financing controls, "
         "including by obtaining a completed Wolfsberg Group CBDDQ;",
         "obtain Senior Management approval before establishing the new relationship; and",
         "document the respective responsibilities of the Bank and the respondent in a signed "
         "correspondent services agreement."])
n("7.2.2", "The Bank will not enter into, or continue, a correspondent relationship with a shell bank. "
           "Respondents must confirm annually that they are not shell banks.")
n("7.2.3", "Correspondent relationships are reviewed at least annually, or sooner on a trigger event "
           "such as adverse media or a change in the respondent's ownership.")

h2("7.3 Politically exposed persons")
n("7.3.1", "<b>Identification.</b> All customers and beneficial owners are screened against a commercial "
           "PEP database at onboarding and daily thereafter. Relationship Managers must also record any "
           "PEP connection disclosed by the customer or otherwise known to them.")
n("7.3.2", "<b>Prominent public functions</b> include: heads of state, heads of government, ministers "
           "and deputy or assistant ministers; members of parliament or similar legislative bodies; "
           "members of the governing bodies of political parties; members of supreme or constitutional "
           "courts or other high-level judicial bodies; members of courts of auditors or of the boards of "
           "central banks; ambassadors, chargés d'affaires and high-ranking officers in the armed forces; "
           "members of the administrative, management or supervisory bodies of state-owned enterprises; "
           "and directors, deputy directors and board members of international organisations.")
n("7.3.3", "<b>Risk assessment.</b> Where a customer or potential customer is a PEP or a family member of "
           "a PEP, the Relationship Manager must assess the level of risk associated with that customer "
           "and the extent of EDD measures to be applied, taking account of the BWRA and of any relevant "
           "information provided by the FCA or HM Treasury.")
n("7.3.4", "<b>Domestic PEPs.</b> The starting point for the assessment of a domestic PEP, or a family "
           "member of a domestic PEP, is that they present a lower level of risk than a non-domestic PEP. "
           "Where no other enhanced risk factors are present, the extent of EDD measures applied will be "
           "less than for a non-domestic PEP.")
n("7.3.5", "<b>Measures.</b> Before establishing or continuing a business relationship with a PEP or a "
           "family member of a PEP, the Bank must:")
bullets(["obtain Senior Management approval (see section 8);",
         "take adequate measures to establish the source of wealth and source of funds involved in the "
         "proposed business relationship or transactions; and",
         "where the relationship is entered into, conduct enhanced ongoing monitoring of the relationship."])
n("7.3.6", "<b>Former PEPs.</b> Where a PEP is no longer entrusted with a prominent public function, the "
           "measures in section 7.3.5 will continue to apply for six months from the date on which the "
           "person ceased to hold that function. After that period the customer may be treated as a "
           "standard-risk customer unless other higher-risk factors are present.")
n("7.3.7", "When a PEP leaves office, the measures in section 7.3.5 cease to apply to that PEP's family "
           "members.")

h2("7.4 Complex or unusual transactions")
n("7.4.1", "Where section 5.6 applies, the Bank must, as far as reasonably possible, examine the "
           "background and purpose of the transaction, and increase the degree and nature of monitoring of "
           "the business relationship in order to determine whether the transaction or the relationship "
           "appears to be suspicious.")
n("7.4.2", "Where staff are not satisfied with the explanation obtained, they must submit an internal "
           "suspicious activity report to the MLRO without delay and must not tip off the customer.")

# 8 — approvals
h1("8. Approvals and escalation")
n("8.1", "EDD approvals must be obtained from the Senior Management approvers below before the "
         "relationship is established or, for existing customers, within 10 working days of the trigger "
         "being identified. Approvals must be recorded in the customer file.")
table([
    ["EDD situation", "Approver (Senior Management)", "Financial Crime Compliance review"],
    ["High risk (CRA rating High)", "Divisional Managing Director", "Required"],
    ["High-risk third country", "Chief Risk Officer or another Executive Committee member", "Required"],
    ["Correspondent relationship", "Chief Risk Officer or another Executive Committee member", "Required"],
    ["Non-domestic PEP or family member", "Executive Committee member and MLRO", "Required"],
    ["Domestic PEP or family member (no other risk factors)", "Head of Financial Crime", "Required"],
    ["Complex or unusual transaction", "Divisional Managing Director", "Required where SAR considered"],
], [62 * mm, 63 * mm, 45 * mm])

# 9 — monitoring
h1("9. Ongoing monitoring and periodic review")
n("9.1", "All EDD relationships are flagged in the transaction monitoring system and subject to lower "
         "alert thresholds and enhanced scenario coverage.")
n("9.2", "EDD relationships are reviewed in full at least every 12 months. The review must refresh the "
         "information obtained under section 6, re-confirm source of wealth and source of funds where "
         "relevant, and re-obtain approval under section 8 to continue the relationship.")
n("9.3", "A trigger event (for example adverse media, a material change in ownership or activity, or a "
         "relevant alert) requires an event-driven review within 30 days.")

# 10 — exit
h1("10. Declining and exiting relationships")
n("10.1", "Where EDD cannot be completed to the Bank's satisfaction, the Bank must not establish the "
          "business relationship or carry out the transaction and, for existing customers, must take "
          "steps to terminate the relationship. The MLRO must consider whether a suspicious activity "
          "report is required.")
n("10.2", "Where a customer is found to have provided false or stolen identification documents, the "
          "relationship must be referred to the MLRO, who will consider whether to submit a suspicious "
          "activity report and whether the relationship should be exited.")

# 11-13
h1("11. Record keeping")
n("11.1", "All EDD information, documents, risk assessments and approvals must be kept for at least five "
          "years after the end of the business relationship or the date of the occasional transaction.")
h1("12. Training")
n("12.1", "All customer-facing staff and Financial Crime Compliance staff complete EDD training on "
          "joining and annually thereafter. Completion is reported to the Board Risk Committee.")
h1("13. Policy governance")
n("13.1", "This Policy is reviewed at least annually by the MLRO and approved by the Board Risk Committee, "
          "or sooner following a material change in law, regulation or the Bank's risk profile.")

# Appendix A
story.append(PageBreak())
h1("Appendix A: EDD checklist")
p("To be completed by the Relationship Manager and retained on the customer file.")
table([
    ["#", "Check", "Done"],
    ["1", "EDD trigger(s) identified and recorded (section 5)", "[   ]"],
    ["2", "Additional information on customer and beneficial owner(s) obtained", "[   ]"],
    ["3", "Purpose and intended nature of relationship documented", "[   ]"],
    ["4", "Source of funds evidenced", "[   ]"],
    ["5", "Source of wealth evidenced (High risk, PEP, high-risk third country)", "[   ]"],
    ["6", "Adverse media and sanctions screening completed", "[   ]"],
    ["7", "Situation-specific measures completed (section 7)", "[   ]"],
    ["8", "Financial Crime Compliance review completed", "[   ]"],
    ["9", "Senior Management approval obtained and recorded (section 8)", "[   ]"],
    ["10", "Enhanced monitoring flag set; review date scheduled", "[   ]"],
], [10 * mm, 140 * mm, 20 * mm])

# Appendix B
h1("Appendix B: Higher-risk factors")
h2("Customer risk factors")
bullets(["the business relationship is conducted in unusual circumstances;",
         "the customer is resident in a geographical area of high risk;",
         "the customer is a legal person or arrangement that is a vehicle for holding personal assets;",
         "the customer is a company with nominee shareholders or shares in bearer form;",
         "the customer is a cash-intensive business;",
         "the customer's corporate structure is unusual or excessively complex given the nature of its business."],
        "bullets")
h2("Product, service, transaction and delivery channel risk factors")
bullets(["the product involves private banking;",
         "the product or transaction might favour anonymity;",
         "non-face-to-face relationships or transactions without safeguards such as a compliant electronic "
         "identification process;",
         "payments received from unknown or unassociated third parties;",
         "new products, business practices or delivery mechanisms, or the use of new or developing technologies;",
         "the provision of nominee directors, nominee shareholders or shadow directors, or the formation of "
         "companies in a third country."], "bullets")
h2("Geographical risk factors")
bullets(["countries identified by credible sources (such as FATF mutual evaluations) as not having "
         "effective AML/CTF systems;",
         "countries identified by credible sources as having significant levels of corruption or other "
         "criminal activity, such as terrorism, money laundering or the production and supply of illicit drugs;",
         "countries subject to sanctions, embargoes or similar measures;",
         "countries providing funding or support for terrorism, or with designated terrorist organisations "
         "operating within their territory;",
         "countries identified by FATF, the IMF, the World Bank, the OECD or other international bodies as "
         "not implementing the FATF Recommendations."], "bullets")


# --------------------------------------------------------------------------- answer key

C, P, M, I, NA = "covered", "partial", "missing", "incorrect", "not_applicable"
KEY = [
    # triggers, reg 33(1)
    ("reg 33(1)(a)", "EDD where high risk is identified by the firm's own risk assessment (reg 18) or in information from supervisors/Treasury/Home Office (regs 17(9), 47)", P, "5.2.1",
     "Covers the firm's own BWRA/CRA only; no reference to risk information made available by supervisory authorities or the Treasury/Home Office."),
    ("reg 33(1)(b)", "EDD for relationships/transactions with persons established in a FATF call-for-action country", I, "3 (High-risk third country), 5.3.1",
     "Trigger exists but is defined by the EU Commission high-risk third country list (Delegated Regulation 2016/1675), not the FATF 'High-Risk Jurisdictions subject to a Call for Action' list required by reg 33(3)(a)."),
    ("reg 33(2)", "Exemption for branches/majority-owned subsidiaries of equivalently supervised groups", C, "5.3.3", ""),
    ("reg 33(3)(c)", "Meaning of 'established in'", C, "5.3.2", ""),
    ("reg 33(1)(c)", "EDD for correspondent relationships", C, "5.4.1", ""),
    ("reg 33(1)(d)", "EDD for PEPs, family members and known close associates", P, "5.5.1",
     "Known close associates of PEPs are omitted throughout (trigger, definitions, measures)."),
    ("reg 33(1)(e)", "EDD where a customer provided false or stolen ID and the firm proposes to continue dealing", M, "10.2 (exit only)",
     "Policy only refers false/stolen ID to the MLRO for SAR/exit consideration; it does not require EDD if the relationship continues."),
    ("reg 33(1)(f)(i)", "EDD for unusually complex or unusually large transactions", C, "5.6.1", ""),
    ("reg 33(1)(f)(ii)", "EDD for an unusual pattern of transactions", C, "5.6.1", ""),
    ("reg 33(1)(f)(iii)", "EDD where transactions have no apparent economic or legal purpose", M, "5.6.1",
     "Omitted from the complex/unusual transaction trigger."),
    ("reg 33(1)(g)", "EDD in any other case which can present a higher risk", C, "5.7.1", ""),
    # measures
    ("reg 33(3A)(a)", "High-risk third country: additional information on customer and beneficial owner", C, "7.1.1(a)", ""),
    ("reg 33(3A)(b)", "High-risk third country: additional information on intended nature of relationship", C, "7.1.1(b)", ""),
    ("reg 33(3A)(c)", "High-risk third country: source of funds and source of wealth of customer and beneficial owner", C, "7.1.1(c)", ""),
    ("reg 33(3A)(d)", "High-risk third country: information on the reasons for the transactions", M, "7.1.1",
     "Not listed among the high-risk third country measures (nor in 6.1)."),
    ("reg 33(3A)(e)", "High-risk third country: senior management approval for establishing or continuing", C, "7.1.1(d), 8.1", ""),
    ("reg 33(3A)(f)", "High-risk third country: enhanced monitoring (number/timing of controls, patterns)", C, "7.1.1(e)", ""),
    ("reg 33(4)(a)", "Complex/unusual transactions: examine background and purpose", C, "7.4.1", ""),
    ("reg 33(4)(b)", "Complex/unusual transactions: increase monitoring to determine whether suspicious", C, "7.4.1", ""),
    ("reg 33(4A)", "Life insurance: consider beneficiary when assessing risk", NA, "1.4", "Bank does not provide life insurance."),
    ("reg 33(4B)", "Life insurance: identify/verify BO of high-risk legal-person beneficiary before payout", NA, "1.4", "Bank does not provide life insurance."),
    ("reg 33(5)", "Additional EDD measures as required by the case", C, "6.2.1", ""),
    ("reg 33(6)", "Take account of customer, product/service/transaction/channel and geographical risk factors", P, "6.3.1, Appendix B",
     "Appendix B omits reg 33(6)(a)(vii) (customer is beneficiary of a life insurance policy - arguably N/A), (a)(viii) (residence/citizenship by investment) and (b)(vii) (transactions in oil, arms, precious metals, tobacco, cultural artefacts, ivory/protected species etc.)."),
    ("reg 33(7)", "Presence of risk factors may not always indicate high risk", C, "6.3.2", ""),
    # correspondent
    ("reg 34(1)(a)", "Correspondent: understand nature of respondent's business", C, "7.2.1(a)", ""),
    ("reg 34(1)(b)", "Correspondent: reputation and quality of supervision", C, "7.2.1(b)", ""),
    ("reg 34(1)(c)", "Correspondent: assess respondent's AML/CTF controls", C, "7.2.1(c)", ""),
    ("reg 34(1)(d)", "Correspondent: senior management approval before new relationship", C, "7.2.1(d), 8.1", ""),
    ("reg 34(1)(e)", "Correspondent: document responsibilities", C, "7.2.1(e)", ""),
    ("reg 34(1)(f)", "Correspondent: be satisfied respondent has verified and monitors customers with direct access to accounts, and can provide CDD data on request", M, "7.2.1",
     "No requirement on payable-through / direct-access accounts."),
    ("reg 34(2)", "No correspondent relationship with a shell bank", C, "7.2.2", ""),
    ("reg 34(3)", "Enhanced measures to avoid respondents known to allow their accounts to be used by shell banks", M, "7.2.2",
     "Only the direct shell bank prohibition is covered."),
    # PEPs
    ("reg 35(1)", "Risk-management systems to determine whether customer/BO is a PEP, family member or known close associate", P, "7.3.1",
     "Screening covers PEPs (and family via database) but the policy never addresses known close associates."),
    ("reg 35(2)", "Systems take account of BWRA, inherent risk, PEP-related risk increase and information from regs 17(9)/47", P, "7.3.3",
     "BWRA and FCA/HMT information referenced in the customer assessment; not expressly in designing the systems."),
    ("reg 35(3)", "Assess level of risk and extent of EDD for PEP customers", C, "7.3.3", ""),
    ("reg 35(3A)", "Domestic PEPs: lower-risk starting point; lesser EDD absent enhanced risk factors", C, "7.3.4", ""),
    ("reg 35(5)(a)", "PEP: senior management approval for establishing or continuing", C, "7.3.5(a), 8.1", ""),
    ("reg 35(5)(b)", "PEP: adequate measures to establish source of wealth and source of funds", C, "7.3.5(b)", ""),
    ("reg 35(5)(c)", "PEP: enhanced ongoing monitoring", C, "7.3.5(c)", ""),
    ("reg 35(6)-(8)", "Life insurance PEP beneficiary requirements", NA, "1.4", "Bank does not provide life insurance."),
    ("reg 35(9)", "Former PEPs: continue measures for at least 12 months (or longer if appropriate)", I, "7.3.6",
     "Policy applies measures for only six months and allows de-classification after that period."),
    ("reg 35(11)", "Family members/KCAs: measures cease when PEP leaves office", C, "7.3.7",
     "Correct for family members (KCAs not addressed, see reg 35(1))."),
    ("reg 35(12)(b)", "Definition of family member", C, "3 (Family member)", ""),
    ("reg 35(12)(c)", "Definition of known close associate", M, "3", "No definition of known close associate."),
    ("reg 35(14)", "Prominent public functions", C, "7.3.2", ""),
]

PLANTED = [k for k in KEY if k[2] in (P, M, I)]


def write_key() -> None:
    KEY_PATH.write_text(json.dumps({
        "document": PDF_PATH.name,
        "fictional": True,
        "benchmark": "MLRs 2017 regs 33-35 (source/MLRs_2017.json), version up to date to 3 July 2026",
        "statuses": {C: "requirement met", P: "requirement partly met", M: "requirement absent",
                     I: "requirement addressed but wrongly / with the wrong standard",
                     NA: "requirement does not apply to this firm and the policy says so"},
        "summary": {s: sum(1 for k in KEY if k[2] == s) for s in (C, P, M, I, NA)},
        "findings": [{"mlr": c, "requirement": r, "expected": s, "policy_ref": ref, "note": note}
                     for c, r, s, ref, note in KEY],
    }, ensure_ascii=False, indent=1) + "\n")


# --------------------------------------------------------------------------- build


def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(RULE)
    canvas.line(20 * mm, 15 * mm, A4[0] - 20 * mm, 15 * mm)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    canvas.drawString(20 * mm, 10.5 * mm, f"{FIRM} | {TITLE} v{VERSION} | Internal")
    canvas.drawRightString(A4[0] - 20 * mm, 10.5 * mm, f"Page {doc.page}")
    canvas.drawCentredString(A4[0] / 2, 6.5 * mm, "Fictional test document - not a real firm or policy")
    canvas.restoreState()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    doc = SimpleDocTemplate(str(PDF_PATH), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=20 * mm, bottomMargin=22 * mm, title=f"{FIRM} - {TITLE}",
                            author="Financial Crime Compliance", subject="Fictional test document")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    write_key()
    print(f"wrote {PDF_PATH.relative_to(ROOT)} and {KEY_PATH.relative_to(ROOT)}")
    print(f"answer key: {len(KEY)} requirements, {len(PLANTED)} planted gaps")


if __name__ == "__main__":
    main()
