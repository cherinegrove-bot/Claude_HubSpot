/**
 * HubSpot workflow custom code action.
 *
 * Enroll on: Contacts
 * Purpose:   Find other contacts with the same phone number and merge
 *            Aircall-created placeholder contacts ("Aircall new contact") into
 *            the real contact, so call activity is tracked on one record.
 *
 * Safety rules:
 *   - Only "Aircall new contact" placeholders are ever merged away.
 *   - If two or more *real* contacts share the number (e.g. spouses, a shared
 *     office line), nothing is merged and the result is REVIEW_NEEDED.
 *   - DRY_RUN = true (the default) only reports what it would merge.
 *     Merges cannot be undone in HubSpot, so run in dry-run mode first.
 *
 * Required action secret:
 *   PRIVATE_APP_ACCESS_TOKEN - a Private App token with scopes:
 *     crm.objects.contacts.read
 *     crm.objects.contacts.write
 */

const hubspot = require('@hubspot/api-client');

const DRY_RUN = true; // set to false once the dry-run results look right
const PLACEHOLDER_LASTNAME = 'Aircall new contact';
const MAX_MERGES_PER_RUN = 3; // more than this is unusual enough to need a person
const CONTACT_PROPERTIES = ['firstname', 'lastname', 'phone', 'mobilephone', 'createdate'];

// Same normalization as the contact-phone-format action.
function toE164(raw) {
  if (!raw) return null;
  const value = String(raw).trim();
  if (/[a-z]/i.test(value)) return null; // extensions or text
  const digits = value.replace(/\D/g, '');
  if (value.startsWith('+')) {
    return digits.length >= 8 && digits.length <= 15 ? `+${digits}` : null;
  }
  if (digits.length === 10) return `+1${digits}`;
  if (digits.length === 11 && digits.startsWith('1')) return `+${digits}`;
  return null;
}

/**
 * The ways the same number is commonly stored in this portal, so duplicates
 * are found even if they haven't been reformatted yet.
 */
function phoneVariants(e164) {
  const variants = new Set([e164]);
  if (e164.startsWith('+1') && e164.length === 12) {
    const d = e164.slice(2);
    const [a, b, c] = [d.slice(0, 3), d.slice(3, 6), d.slice(6)];
    variants.add(d);
    variants.add(`1${d}`);
    variants.add(`+1 ${a}-${b}-${c}`);
    variants.add(`(${a}) ${b}-${c}`);
    variants.add(`${a}-${b}-${c}`);
    variants.add(`${a}.${b}.${c}`);
  }
  return [...variants];
}

const isPlaceholder = (contact) =>
  (contact.properties.lastname || '').trim().toLowerCase() === PLACEHOLDER_LASTNAME.toLowerCase();

exports.main = async (event) => {
  const hubspotClient = new hubspot.Client({ accessToken: process.env.PRIVATE_APP_ACCESS_TOKEN });
  const contactId = String(event.object.objectId);

  const contact = await hubspotClient.crm.contacts.basicApi.getById(contactId, CONTACT_PROPERTIES);
  const e164 = toE164(contact.properties.phone) || toE164(contact.properties.mobilephone);
  if (!e164) return buildOutput('NO_PHONE');

  const variants = phoneVariants(e164);
  const search = await hubspotClient.crm.contacts.searchApi.doSearch({
    filterGroups: [
      { filters: [{ propertyName: 'phone', operator: 'IN', values: variants }] },
      { filters: [{ propertyName: 'mobilephone', operator: 'IN', values: variants }] },
    ],
    properties: CONTACT_PROPERTIES,
    limit: 20,
  });

  const matches = search.results.filter((c) => String(c.id) !== contactId);
  if (matches.length === 0) return buildOutput('NO_DUPLICATE');

  const group = [contact, ...matches];
  const real = group.filter((c) => !isPlaceholder(c));
  const byOldest = (a, b) => new Date(a.properties.createdate) - new Date(b.properties.createdate);

  if (real.length > 1) {
    return buildOutput('REVIEW_NEEDED', null, [], group.length,
      `${real.length} non-placeholder contacts share ${e164}: ${real.map((c) => c.id).join(', ')}`);
  }

  // Keep the one real contact; if every record is a placeholder, keep the oldest.
  const primary = real.length === 1 ? real[0] : [...group].sort(byOldest)[0];
  const toMerge = group.filter((c) => c.id !== primary.id && isPlaceholder(c));

  if (toMerge.length === 0) return buildOutput('NO_DUPLICATE', primary.id, [], group.length);
  if (toMerge.length > MAX_MERGES_PER_RUN) {
    return buildOutput('REVIEW_NEEDED', primary.id, toMerge.map((c) => c.id), group.length,
      `${toMerge.length} placeholders share ${e164}; over the per-run limit of ${MAX_MERGES_PER_RUN}`);
  }

  const mergeIds = toMerge.map((c) => String(c.id));
  if (DRY_RUN) return buildOutput('WOULD_MERGE', primary.id, mergeIds, group.length);

  let primaryId = String(primary.id);
  const merged = [];
  for (const id of mergeIds) {
    try {
      const response = await hubspotClient.apiRequest({
        method: 'POST',
        path: '/crm/v3/objects/contacts/merge',
        body: { primaryObjectId: primaryId, objectIdToMerge: id },
      });
      const result = await response.json();
      if (result && result.id) primaryId = String(result.id); // keep following the surviving record
      merged.push(id);
    } catch (error) {
      return buildOutput('MERGE_FAILED', primaryId, merged, group.length,
        `Failed merging ${id} into ${primaryId}: ${error.message}`);
    }
  }

  return buildOutput('MERGED', primaryId, merged, group.length);
};

function buildOutput(mergeResult, primaryContactId = null, mergedContactIds = [], matchCount = 0, note = null) {
  return {
    outputFields: {
      mergeResult, // MERGED | WOULD_MERGE | NO_DUPLICATE | NO_PHONE | REVIEW_NEEDED | MERGE_FAILED
      primaryContactId: primaryContactId ? String(primaryContactId) : null,
      mergedContactIds: mergedContactIds.join(','),
      matchCount,
      note,
    },
  };
}

exports.toE164 = toE164;
exports.phoneVariants = phoneVariants;
