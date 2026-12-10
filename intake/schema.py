"""The three document types and the fields read from each.

Every field has a kind, which decides how an answer is compared with the right one and how it is exported.
"""

DOC_TYPES = ["certificate", "declarations", "application"]

DOC_TYPE_LABEL = {"certificate": "Certificate of insurance", "declarations": "Policy declarations page",
                  "application": "New-business application"}

POLICY_TYPES = ["homeowners", "businessowners", "commercial package"]
COVERAGES = ["general liability", "commercial auto", "workers compensation", "commercial property",
             "umbrella", "professional liability", "cyber"]

# field -> (kind, help shown to the model, label shown to people)
FIELDS = {
    "certificate": {
        "insured": ("text", "the business the certificate is about (the insured), not the holder", "Insured"),
        "certificate_holder": ("text", "who the certificate is issued to (the holder), name only", "Certificate holder"),
        "producer": ("text", "the insurance agency that issued the certificate", "Producer (issuing agency)"),
        "gl_carrier": ("text", "insurance company for general liability", "GL carrier"),
        "gl_policy_number": ("code", "general liability policy number, exactly as printed", "GL policy number"),
        "gl_effective_date": ("date", "general liability start date, YYYY-MM-DD", "GL effective"),
        "gl_expiration_date": ("date", "general liability end date, YYYY-MM-DD", "GL expires"),
        "gl_each_occurrence": ("money", "general liability each-occurrence limit, number only", "GL each occurrence"),
        "gl_aggregate": ("money", "general liability general aggregate limit, number only", "GL aggregate"),
        "auto_carrier": ("text", "insurance company for auto liability, or empty if no auto line", "Auto carrier"),
        "auto_policy_number": ("code", "auto liability policy number, or empty if none", "Auto policy number"),
        "auto_expiration_date": ("date", "auto liability end date YYYY-MM-DD, or empty if none", "Auto expires"),
        "auto_combined_single_limit": ("money", "auto combined single limit, number only, or empty if none",
                                       "Auto combined single limit"),
        "additional_insured": ("yesno", "is the certificate holder named as additional insured: yes or no",
                               "Additional insured"),
    },
    "declarations": {
        "named_insured": ("text", "the named insured on the policy", "Named insured"),
        "mailing_address": ("address", "the named insured's mailing address, one line", "Mailing address"),
        "carrier": ("text", "the insurance company writing the policy", "Carrier"),
        "policy_number": ("code", "this policy's number exactly as printed (not a prior or replaced policy)",
                          "Policy number"),
        "policy_type": ("enum", "one of: " + ", ".join(POLICY_TYPES), "Policy type"),
        "effective_date": ("date", "policy period start, YYYY-MM-DD", "Effective"),
        "expiration_date": ("date", "policy period end, YYYY-MM-DD", "Expires"),
        "total_premium": ("money", "total policy premium, number only (not including fees or taxes)", "Total premium"),
        "property_limit": ("money", "dwelling or building limit, number only", "Property limit"),
        "liability_limit": ("money", "liability limit per occurrence, number only", "Liability limit"),
        "deductible": ("money", "the all-peril or property deductible, number only", "Deductible"),
    },
    "application": {
        "applicant_name": ("text", "the business applying for insurance", "Applicant"),
        "business_type": ("text", "what the business does, a few words", "Business type"),
        "mailing_address": ("address", "applicant's mailing address, one line", "Mailing address"),
        "years_in_business": ("int", "whole years in business as of 2026, a number", "Years in business"),
        "number_of_employees": ("int", "total employees, a number", "Employees"),
        "annual_revenue": ("money", "estimated annual revenue or sales, number only", "Annual revenue"),
        "requested_effective_date": ("date", "date coverage should start, YYYY-MM-DD (not the date signed)",
                                     "Requested start"),
        "requested_coverages": ("set", "coverages requested, separated by semicolons, from: " + "; ".join(COVERAGES),
                                "Coverages requested"),
        "prior_carrier": ("text", "current or prior insurance company, or 'none'", "Prior carrier"),
        "prior_losses": ("yesno", "any losses or claims in the past 5 years: yes or no", "Losses in last 5 years"),
        "contact_name": ("text", "the person to contact at the applicant", "Contact"),
        "contact_phone": ("phone", "contact's phone number", "Contact phone"),
    },
}


def fields(doc_type):
    return list(FIELDS[doc_type])


def kind(doc_type, field):
    return FIELDS[doc_type][field][0]


def label(doc_type, field):
    return FIELDS[doc_type][field][2]
