/**
 * HubSpot workflow custom code action.
 *
 * Enroll on: Companies (primary use) or Tickets (optional companion workflow)
 * Purpose:   Make the Company's "Primary Contact" the contact on every Ticket
 *            associated to that Company with the "Transitions" label.
 *            When the Primary Contact changes, the old contact is removed from
 *            the ticket and the new one is added.
 *
 * The action is idempotent: it compares what the ticket should have to what it
 * has and changes only the difference, so it is safe to re-run as often as you like.
 *
 * Required action secret:
 *   PRIVATE_APP_ACCESS_TOKEN - a Private App token with scopes:
 *     crm.objects.companies.read
 *     crm.objects.contacts.read
 *     crm.objects.contacts.write
 *     tickets
 */

const hubspot = require('@hubspot/api-client');

// Association labels in this portal (from the association schema).
const COMPANY_TO_CONTACT_PRIMARY_CONTACT = 1; // Company -> Contact "Primary Contact"
const COMPANY_TO_TICKET_TRANSITIONS = 69; // Company -> Ticket "Transitions"
const TICKET_TO_COMPANY_TRANSITIONS = 70; // Ticket -> Company "Transitions"
const TICKET_TO_CONTACT_TRANSITION = 72; // Ticket -> Contact "Transition"
const USER_DEFINED = 'USER_DEFINED';

// Set to false to leave contacts on closed tickets (e.g. "Transition Completed") untouched.
const INCLUDE_CLOSED_TICKETS = true;

exports.main = async (event) => {
  const client = new hubspot.Client({ accessToken: process.env.PRIVATE_APP_ACCESS_TOKEN });
  const enrolledType = String(event.object.objectType || 'COMPANY').toUpperCase();
  const enrolledId = String(event.object.objectId);

  // Work out which companies to sync.
  let companyIds;
  if (enrolledType === 'TICKET') {
    const ticketToCompanies = await getAllAssociations(client, 'tickets', enrolledId, 'companies');
    companyIds = idsWithLabel(ticketToCompanies, TICKET_TO_COMPANY_TRANSITIONS);
    if (companyIds.length === 0) return output('NO_TRANSITIONS_COMPANY', [], [], [], []);
  } else {
    companyIds = [enrolledId];
  }

  const summary = { primaryContacts: [], tickets: [], added: [], removed: [] };
  let status = 'IN_SYNC';

  for (const companyId of companyIds) {
    const companyToContacts = await getAllAssociations(client, 'companies', companyId, 'contacts');
    const primaryContactIds = idsWithLabel(companyToContacts, COMPANY_TO_CONTACT_PRIMARY_CONTACT);

    const companyToTickets = await getAllAssociations(client, 'companies', companyId, 'tickets');
    let ticketIds = idsWithLabel(companyToTickets, COMPANY_TO_TICKET_TRANSITIONS);
    if (enrolledType === 'TICKET') ticketIds = ticketIds.filter((id) => id === enrolledId);
    if (!INCLUDE_CLOSED_TICKETS) ticketIds = await filterOpenTickets(client, ticketIds);

    summary.primaryContacts.push(...primaryContactIds);
    summary.tickets.push(...ticketIds);

    if (ticketIds.length === 0) {
      if (status === 'IN_SYNC') status = 'NO_TRANSITIONS_TICKET';
      continue;
    }
    if (primaryContactIds.length === 0) {
      // Don't strip a ticket's contact just because the Primary Contact label
      // was removed and not yet reassigned. Flag it and leave the ticket alone.
      status = 'NO_PRIMARY_CONTACT';
      continue;
    }

    for (const ticketId of ticketIds) {
      const ticketToContacts = await getAllAssociations(client, 'tickets', ticketId, 'contacts');
      const currentTransitionContacts = idsWithLabel(ticketToContacts, TICKET_TO_CONTACT_TRANSITION);

      const toAdd = primaryContactIds.filter((id) => !currentTransitionContacts.includes(id));
      const toRemove = currentTransitionContacts.filter((id) => !primaryContactIds.includes(id));

      for (const contactId of toAdd) {
        // Adds the association with the "Transition" label (creates it, or adds
        // the label if the contact was already associated without it).
        await client.crm.associations.v4.basicApi.create('tickets', ticketId, 'contacts', contactId, [
          { associationCategory: USER_DEFINED, associationTypeId: TICKET_TO_CONTACT_TRANSITION },
        ]);
        summary.added.push(`${ticketId}:${contactId}`);
      }

      for (const contactId of toRemove) {
        // The previous Primary Contact: remove them from the ticket entirely.
        await client.crm.associations.v4.basicApi.archive('tickets', ticketId, 'contacts', contactId);
        summary.removed.push(`${ticketId}:${contactId}`);
      }

      if ((toAdd.length || toRemove.length) && status === 'IN_SYNC') status = 'UPDATED';
    }
  }

  return output(status, summary.primaryContacts, summary.tickets, summary.added, summary.removed);
};

async function getAllAssociations(client, fromType, fromId, toType) {
  const results = [];
  let after;
  do {
    const page = await client.crm.associations.v4.basicApi.getPage(fromType, fromId, toType, after, 500);
    results.push(...page.results);
    after = page.paging && page.paging.next ? page.paging.next.after : undefined;
  } while (after);
  return results;
}

function idsWithLabel(associations, typeId) {
  return associations
    .filter((a) =>
      (a.associationTypes || []).some(
        (t) => t.category === USER_DEFINED && Number(t.typeId) === typeId
      )
    )
    .map((a) => String(a.toObjectId));
}

async function filterOpenTickets(client, ticketIds) {
  if (ticketIds.length === 0) return [];
  const res = await client.crm.tickets.batchApi.read({
    inputs: ticketIds.map((id) => ({ id })),
    properties: ['hs_is_closed'],
  });
  return res.results.filter((t) => t.properties.hs_is_closed !== 'true').map((t) => t.id);
}

function output(status, primaryContactIds, ticketIds, added, removed) {
  return {
    outputFields: {
      syncStatus: status,
      primaryContactIds: [...new Set(primaryContactIds)].join(';'),
      transitionsTicketIds: [...new Set(ticketIds)].join(';'),
      contactsAdded: added.join(';'),
      contactsRemoved: removed.join(';'),
    },
  };
}
