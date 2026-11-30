'use strict';
// Node resolves an installed, reviewed .json record before this public fallback.
// With no private incident there is nothing to reconcile or dispatch.
module.exports = Object.freeze({
  schema: 'lion.public-no-reviewed-preclick-incident/v1',
  request_id: '__no_reviewed_incident__',
  dispatch: null,
  ledger: null
});
