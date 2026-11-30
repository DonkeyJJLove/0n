/* Owner-fixed empty catalog. Real candidate module builds the entire panel.
 * This fixture supplies no goal text, selector assertions, code or credentials.
 * Mutations and any request beyond this one read fail closed. */
globalThis.LionStudio = Object.freeze({
  async apiWorkbench(path, body) {
    if (path !== '/api/devices/catalog' || body !== undefined)
      throw Error('STUDIO_FIXTURE_READ_ONLY_CATALOG_SCOPE');
    return {records: [], templates: [], devices: [], contracts: [], bindings: [], functions: []};
  }
});
