/**
 * HubSpot workflow custom code action.
 *
 * Enroll on: Contacts
 * Purpose:   Rewrite the contact's phone fields in E.164 format (+15551234567),
 *            the format Aircall uses when it looks up a caller. When the stored
 *            format differs (e.g. "(555) 123-4567"), Aircall fails to match the
 *            caller, creates an "Aircall new contact" duplicate and logs the call
 *            there instead of on the real contact.
 *
 * Required action secret:
 *   PRIVATE_APP_ACCESS_TOKEN - a Private App token with scopes:
 *     crm.objects.contacts.read
 *     crm.objects.contacts.write
 */

const hubspot = require('@hubspot/api-client');

// Contact phone properties to normalize.
const PHONE_PROPERTIES = ['phone', 'mobilephone', 'alt__phone'];

/**
 * Normalize a phone number to E.164. Numbers without a "+" are treated as
 * North American (country code 1). Returns null when the value can't be
 * normalized safely (wrong digit count, extensions, letters), so it is left
 * untouched rather than guessed at.
 */
function toE164(raw) {
  if (!raw) return null;
  const value = String(raw).trim();
  if (/[a-z]/i.test(value)) return null; // extensions ("x12", "ext. 4") or text

  const digits = value.replace(/\D/g, '');
  if (value.startsWith('+')) {
    return digits.length >= 8 && digits.length <= 15 ? `+${digits}` : null;
  }
  if (digits.length === 10) return `+1${digits}`;
  if (digits.length === 11 && digits.startsWith('1')) return `+${digits}`;
  return null;
}

exports.main = async (event) => {
  const hubspotClient = new hubspot.Client({ accessToken: process.env.PRIVATE_APP_ACCESS_TOKEN });
  const contactId = event.object.objectId;

  const contact = await hubspotClient.crm.contacts.basicApi.getById(contactId, PHONE_PROPERTIES);

  const updates = {};
  const invalidFields = [];
  for (const property of PHONE_PROPERTIES) {
    const current = contact.properties[property];
    if (!current) continue;
    const normalized = toE164(current);
    if (!normalized) {
      invalidFields.push(property);
    } else if (normalized !== current) {
      updates[property] = normalized;
    }
  }

  if (Object.keys(updates).length > 0) {
    await hubspotClient.crm.contacts.basicApi.update(contactId, { properties: updates });
  }

  let formatResult = 'NO_CHANGE';
  if (Object.keys(updates).length > 0) formatResult = 'UPDATED';
  else if (invalidFields.length > 0) formatResult = 'INVALID';

  return {
    outputFields: {
      formatResult, // UPDATED | NO_CHANGE | INVALID
      updatedFields: Object.keys(updates).join(','),
      invalidFields: invalidFields.join(','),
      phone: updates.phone || contact.properties.phone || null,
    },
  };
};

exports.toE164 = toE164;
