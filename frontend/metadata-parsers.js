// Reads metadata files in the browser. Same parsers as on the Assess page.

// ── Vocabulary detection ───────────────────────────────────────
// Maps known vocabulary indicators to vocab names.
// The output string is searched by the backend check_i2 / check_vocabulary.
// Include both the display name AND raw indicator strings so the backend
// finds them when it does: str(metadata.custom).lower()
const VOCAB_INDICATORS = [
    // schema.org
    { patterns: ['schema.org', '"@context"', "'@context'", 'schema:'], names: ['schema.org', 'schema.org', '"@context"'] },
    // Dublin Core / dcterms
    { patterns: ['purl.org/dc/terms', 'purl.org/dc/elements', 'dcterms:', 'dc:', 'dc.title', 'dc.creator', 'dublin core'], names: ['Dublin Core', 'dcterms:', 'dc:'] },
    // DCAT
    { patterns: ['w3.org/ns/dcat', 'dcat:', 'dcat.'], names: ['DCAT', 'dcat:'] },
    // SKOS
    { patterns: ['w3.org/2004/02/skos', 'skos:', 'skos.'], names: ['SKOS', 'skos:'] },
    // FOAF
    { patterns: ['xmlns.com/foaf', 'foaf:'], names: ['FOAF', 'foaf:'] },
    // AGROVOC
    { patterns: ['agrovoc', 'aims.fao.org', 'agrovoc.fao.org'], names: ['AGROVOC', 'agrovoc'] },
    // MeSH
    { patterns: ['id.nlm.nih.gov/mesh', 'nlm.nih.gov/mesh', 'meshb.nlm', 'mesh'], names: ['MeSH', 'mesh'] },
    // ENVO
    { patterns: ['purl.obolibrary.org/obo/envo', 'ebi.ac.uk/ols/ontologies/envo', 'envo'], names: ['ENVO', 'envo'] },
    // DDI
    { patterns: ['ddialliance.org', 'ddi:', 'ddi.'], names: ['DDI', 'ddi'] },
    // OWL
    { patterns: ['w3.org/2002/07/owl', 'owl:'], names: ['OWL', 'owl:'] },
    // PROV
    { patterns: ['w3.org/ns/prov', 'prov:'], names: ['PROV', 'prov:'] },
];

function detectVocabularies(rawText) {
    const lower = rawText.toLowerCase();
    const collected = new Set();
    VOCAB_INDICATORS.forEach(({ patterns, names }) => {
        for (const pat of patterns) {
            if (lower.includes(pat)) {
                names.forEach(n => collected.add(n));
                break;
            }
        }
    });
    return [...collected].join(', ');
}

// ── File parsers ───────────────────────────────────────────────
function parseJSON(text) {
    let data;
    try { data = JSON.parse(text); } catch(e) { throw new Error('Invalid JSON file'); }

    const result = { source: 'json_upload' };
    const detectedFromText = detectVocabularies(text);

    // --- schema.org JSON-LD ---
    if (data['@context'] || data['@type']) {
        const ctx = data['@context'] || '';
        result.identifier   = data.identifier || data['@id'] || '';
        result.title        = data.name || data.title || '';
        result.description  = data.description || '';
        result.creator      = extractCreator(data.creator || data.author);
        result.license      = data.license || data.licenseUrl || '';
        result.formats      = extractFormats(data.encodingFormat || data.fileFormat || data.distribution);
        result.access_url   = data.url || data.distribution?.[0]?.contentUrl || '';
        result.provenance_date = data.datePublished || data.dateModified || '';
        // schema.org context IS the vocabulary indicator
        const ctxStr = typeof ctx === 'string' ? ctx : JSON.stringify(ctx);
        result.detected_vocabularies = mergeVocabs(detectedFromText, detectVocabularies(ctxStr));
    }

    // --- DataCite JSON (has "data.attributes" or top-level DataCite fields) ---
    else {
        const attrs = data.data?.attributes || data.attributes || data;

        result.identifier   = attrs.doi || attrs.identifier || data.id || '';
        result.title        = extractTitle(attrs.titles || attrs.title);
        result.description  = extractDesc(attrs.descriptions || attrs.description);
        result.creator      = extractCreatorDC(attrs.creators || attrs.creator);
        result.license      = extractLicense(attrs.rightsList || attrs.rights || attrs.license);
        result.formats      = attrs.formats || [];
        result.access_url   = attrs.url || '';
        result.provenance_date = attrs.publicationYear?.toString() ||
                                 attrs.dates?.[0]?.date || '';

        // Extract subjectScheme values — this is where AGROVOC, MeSH etc. appear in DataCite
        const subjects = attrs.subjects || [];
        const schemeVocabs = [];
        subjects.forEach(s => {
            const scheme = s.subjectScheme || s.schemeUri || '';
            const uri    = s.valueUri || s.schemeUri || '';
            if (scheme) schemeVocabs.push(scheme.toLowerCase());
            if (uri)    schemeVocabs.push(uri.toLowerCase());
        });

        const schemesStr = schemeVocabs.join(', ');
        result.detected_vocabularies = mergeVocabs(detectedFromText, detectVocabularies(schemesStr), schemesStr);
    }

    return result;
}

function parseXML(text) {
    let doc;
    try {
        const parser = new DOMParser();
        doc = parser.parseFromString(text, 'application/xml');
        if (doc.querySelector('parsererror')) throw new Error('parse error');
    } catch(e) { throw new Error('Invalid XML file'); }

    const result = { source: 'xml_upload' };

    // Helper: get text content of first matching element
    const get = (tag) => doc.getElementsByTagName(tag)[0]?.textContent?.trim() || '';
    const getAll = (tag) => [...doc.getElementsByTagName(tag)].map(el => el.textContent.trim()).filter(Boolean);

    // --- Dublin Core (OAI-PMH / oai_dc) ---
    const isDC = text.includes('oai_dc') || text.includes('dc:title') || text.includes('purl.org/dc');
    if (isDC) {
        result.identifier   = get('dc:identifier') || get('identifier');
        result.title        = get('dc:title') || get('title');
        result.description  = get('dc:description') || get('description');
        result.creator      = get('dc:creator') || get('creator');
        result.license      = get('dc:rights') || get('rights');
        result.formats      = getAll('dc:format').concat(getAll('format'));
        result.access_url   = get('dc:identifier') || '';
        result.provenance_date = get('dc:date') || get('date');
    }

    // --- DataCite XML ---
    else {
        result.identifier   = get('identifier') || get('doi');
        result.title        = get('title');
        result.description  = get('description');
        result.creator      = getAll('creatorName').join('; ') || getAll('creator').join('; ');
        result.license      = get('rights') || get('rightsURI');
        result.formats      = getAll('format');
        result.access_url   = get('identifier') || '';
        result.provenance_date = get('publicationYear') || get('date');
    }

    // Extract subjectScheme attributes — DataCite XML uses these for AGROVOC, MeSH etc.
    const subjectEls = doc.getElementsByTagName('subject');
    const schemeVocabs = [];
    for (let i = 0; i < subjectEls.length; i++) {
        const scheme    = subjectEls[i].getAttribute('subjectScheme') || '';
        const schemeURI = subjectEls[i].getAttribute('schemeURI') || subjectEls[i].getAttribute('schemeUri') || '';
        const valueURI  = subjectEls[i].getAttribute('valueURI') || '';
        if (scheme)    schemeVocabs.push(scheme.toLowerCase());
        if (schemeURI) schemeVocabs.push(schemeURI.toLowerCase());
        if (valueURI)  schemeVocabs.push(valueURI.toLowerCase());
    }

    // Scan raw XML text for namespace declarations and known vocab URIs
    const textVocabs  = detectVocabularies(text);
    const schemeStr   = schemeVocabs.join(', ');
    const schemeNames = detectVocabularies(schemeStr);
    // Also include raw scheme values so backend can match profile.required_vocabulary
    result.detected_vocabularies = mergeVocabs(textVocabs, schemeNames, schemeStr);

    return result;
}

function parseTurtle(text) {
    const result = { source: 'ttl_upload' };

    // ── 1. Extract @prefix declarations ──────────────────────────
    const prefixMap = {};
    const prefixRe  = /@prefix\s+(\S*:)\s*<([^>]+)>\s*\./gi;
    let pm;
    while ((pm = prefixRe.exec(text)) !== null) prefixMap[pm[1]] = pm[2];

    // ── 2. Extract subject URI ────────────────────────────────────
    // Pattern: <uri> a ... OR <uri>\n  a ...
    const subjectRe = /<([^>]+)>\s*(?:\r?\n\s*)?\s+(?:a|rdf:type)\b/;
    const subjectM  = text.match(subjectRe);
    const subjectURI = subjectM ? subjectM[1] : '';

    // ── 3. Robust predicate extractor ────────────────────────────
    // Handles:  predicate "value"          (string literal)
    //           predicate "value"@lang     (language-tagged)
    //           predicate "value"^^xsd:X   (typed literal)
    //           predicate <uri>            (URI reference — used for license, identifier etc.)
    //           predicate\n    "value"     (value on next line)
    function extractTTL(predicates) {
        for (const pred of predicates) {
            const esc = pred.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            // String literal (double or single quotes, optional lang/type suffix)
            const reStr = new RegExp(esc + '\\s+"((?:[^"\\\\]|\\\\.)*)"', 'i');
            const mStr  = text.match(reStr);
            if (mStr && mStr[1]) return mStr[1].trim();

            const reStr2 = new RegExp(esc + "\\s+'((?:[^'\\\\]|\\\\.)*)'", 'i');
            const mStr2  = text.match(reStr2);
            if (mStr2 && mStr2[1]) return mStr2[1].trim();

            // URI reference in angle brackets
            const reURI = new RegExp(esc + '\\s+<([^>]+)>', 'i');
            const mURI  = text.match(reURI);
            if (mURI && mURI[1]) return mURI[1].trim();
        }
        return '';
    }

    // ── 4. Extract formats from dcat:mediaType / dcat:format ─────
    function extractAllTTL(predicates) {
        const vals = [];
        for (const pred of predicates) {
            const esc = pred.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const re  = new RegExp(esc + '\\s+"([^"]+)"', 'gi');
            let m;
            while ((m = re.exec(text)) !== null) vals.push(m[1].trim());
            const reURI = new RegExp(esc + '\\s+<([^>]+)>', 'gi');
            while ((m = reURI.exec(text)) !== null) vals.push(m[1].trim());
        }
        return [...new Set(vals)];
    }

    // ── 5. Fill metadata fields ───────────────────────────────────
    result.title = extractTTL(['dcterms:title', 'dc:title', 'schema:name', 'rdfs:label', 'dct:title']);
    result.description = extractTTL(['dcterms:description', 'dc:description', 'schema:description', 'dct:description']);
    result.license = extractTTL(['dcterms:license', 'schema:license', 'cc:license', 'dct:license']);

    // Creator: try direct string/URI first, then blank node [ foaf:name "..." ]
    const creatorDirect = extractTTL(['dcterms:creator', 'dc:creator', 'schema:creator', 'schema:author', 'dct:creator']);
    if (creatorDirect) {
        result.creator = creatorDirect;
    } else {
        // Blank node pattern: dcterms:creator [ foaf:name "Jump Srinualnad" ]
        const creatorPredList = ['dcterms:creator', 'dct:creator', 'dc:creator', 'schema:creator', 'schema:author'];
        let creatorFound = '';
        for (const pred of creatorPredList) {
            const esc = pred.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const blankIdx = text.search(new RegExp(esc + '\\s*\\[', 'i'));
            if (blankIdx === -1) continue;
            const start = text.indexOf('[', blankIdx);
            const end   = text.indexOf(']', start);
            if (start === -1 || end === -1) continue;
            const inner = text.slice(start + 1, end);
            const nameRe = /(?:foaf:name|vcard:fn|vcard:hasName|schema:name|rdfs:label)\s+"([^"]+)"/i;
            const m = inner.match(nameRe);
            if (m && m[1]) { creatorFound = m[1].trim(); break; }
        }
        result.creator = creatorFound;
    }
    result.provenance_date = extractTTL(['dcterms:issued', 'dcterms:created', 'dcterms:modified', 'schema:datePublished', 'dct:issued']);
    result.formats = extractAllTTL(['dcat:mediaType', 'dcat:format', 'dcterms:format', 'dc:format']);

    // Identifier: prefer dcterms:identifier, then subject URI
    result.identifier = extractTTL(['dcterms:identifier', 'schema:identifier', 'dct:identifier']) || subjectURI;
    result.access_url = extractTTL(['dcat:accessURL', 'schema:url', 'foaf:homepage']) || result.identifier || subjectURI;

    // ── 6. Vocabulary detection ───────────────────────────────────
    // Scan raw text AND prefix URIs AND prefix keys (e.g. "dcterms:", "dcat:")
    const prefixUriText = Object.values(prefixMap).join(' ');
    const prefixKeyText = Object.keys(prefixMap).join(' ');
    result.detected_vocabularies = mergeVocabs(
        detectVocabularies(text),
        detectVocabularies(prefixUriText),
        prefixKeyText   // raw prefix keys like "dcterms:" "dcat:" — backend searches for these
    );

    return result;
}

// ── Helper: merge vocab strings, deduplicate ───────────────────
function mergeVocabs(...parts) {
    const all = new Set();
    parts.forEach(p => {
        if (p) p.split(',').map(s => s.trim()).filter(Boolean).forEach(s => all.add(s));
    });
    return [...all].join(', ');
}

// ── Helper: extract fields from DataCite structures ────────────
function extractTitle(titles) {
    if (!titles) return '';
    if (typeof titles === 'string') return titles;
    if (Array.isArray(titles)) return titles[0]?.title || titles[0] || '';
    return '';
}

function extractDesc(descs) {
    if (!descs) return '';
    if (typeof descs === 'string') return descs;
    if (Array.isArray(descs)) return descs[0]?.description || descs[0] || '';
    return '';
}

function extractCreator(creator) {
    if (!creator) return '';
    if (typeof creator === 'string') return creator;
    if (creator.name) return creator.name;
    if (Array.isArray(creator)) return creator.map(c => c.name || c).join('; ');
    return '';
}

function extractCreatorDC(creators) {
    if (!creators) return '';
    if (typeof creators === 'string') return creators;
    if (Array.isArray(creators)) return creators.map(c => c.name || c.creatorName || c).join('; ');
    return '';
}

function extractLicense(rights) {
    if (!rights) return '';
    if (typeof rights === 'string') return rights;
    if (Array.isArray(rights)) return rights[0]?.rightsUri || rights[0]?.rights || rights[0] || '';
    return '';
}

function extractFormats(fmts) {
    if (!fmts) return [];
    if (typeof fmts === 'string') return [fmts];
    if (Array.isArray(fmts)) {
        return fmts.map(f => {
            if (typeof f === 'string') return f;
            return f.encodingFormat || f.fileFormat || f.format || '';
        }).filter(Boolean);
    }
    return [];
}

function readFileAsText(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload  = e => resolve(e.target.result);
        reader.onerror = () => reject(new Error('Could not read file'));
        reader.readAsText(file);
    });
}

function parseMetadataFile(name, text) {
    name = name.toLowerCase();
    if (name.endsWith('.ttl') || name.endsWith('.turtle')) return parseTurtle(text);
    if (name.endsWith('.xml') || name.endsWith('.rdf'))    return parseXML(text);
    if (name.endsWith('.json') || name.endsWith('.jsonld')) return parseJSON(text);
    try { return parseJSON(text); } catch (e) { /* not JSON */ }
    try { return parseXML(text); } catch (e) { return parseTurtle(text); }
}

// Keywords help to recognise the research field of a dataset
function extractKeywords(name, text) {
    name = name.toLowerCase();
    let found = [];
    try {
        if (name.endsWith('.ttl') || name.endsWith('.turtle')) {
            const re = /(?:dcat:keyword|dcterms:subject|dct:subject|dc:subject|schema:keywords)\s+((?:"[^"]*"(?:@[\w-]+)?\s*,?\s*)+)/g;
            for (const m of text.matchAll(re)) {
                found.push(...[...m[1].matchAll(/"([^"]*)"/g)].map(x => x[1]));
            }
        } else if (name.endsWith('.xml') || name.endsWith('.rdf')) {
            const doc = new DOMParser().parseFromString(text, 'application/xml');
            ['subject', 'dc:subject', 'dcat:keyword'].forEach(tag => {
                found.push(...[...doc.getElementsByTagName(tag)].map(el => el.textContent));
            });
        } else {
            const data = JSON.parse(text);
            const attrs = data.data?.attributes || data.attributes || data;
            const list = data.keywords || attrs.subjects || [];
            found = (typeof list === 'string' ? list.split(',') : list)
                .map(k => typeof k === 'string' ? k : (k.subject || k.name || ''));
        }
    } catch (e) { /* keywords are optional */ }
    return [...new Set(found.map(k => String(k).trim()).filter(Boolean))].slice(0, 30);
}
