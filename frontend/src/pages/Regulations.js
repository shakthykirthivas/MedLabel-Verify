import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import Navbar from '../components/Navbar';
import { API_URL } from '../config';
import './Regulations.css';

const REGULATIONS = [
  {
    country: 'USA',
    authority: 'FDA',
    fullName: 'Food and Drug Administration',
    framework: '21 CFR Part 801 / UDI Rule',
    summary: "The FDA requires medical device labels to carry a Unique Device Identifier (UDI), manufacturer details, and clear warnings. Some devices also have extra labeling rules tied to their device type.",
    requiredFields: [
      { name: 'Device Name', note: 'Statement of identity. Required on over-the-counter devices in package form (21 CFR 801.61).' },
      { name: 'UDI', note: 'Device Identifier (DI) + Production Identifier (PI), unless an exception applies (21 CFR 801.20).' },
      { name: 'Manufacturer', note: 'Name and place of business of manufacturer or distributor.' },
      { name: 'Rx Only', note: 'Prescription statement for prescription devices (21 CFR 801.109).' },
      { name: 'FDA-compliant labeling', note: 'Compliance with 21 CFR 801 labeling requirements.' },
    ],
    optionalFields: [
      { name: 'Storage Conditions', note: 'Temperature and humidity storage guidelines.' },
      { name: 'Sterility Indicator', note: 'Required for sterile devices; optional for non-sterile.' },
      { name: 'Country of Origin', note: 'Optional but recommended for import/export.' },
      { name: 'Warnings', note: 'No general FDA label rule confirmed; many devices carry specific warnings.' },
      { name: 'Expiry Date', note: 'Carried in the UDI production identifier where applicable (21 CFR 801.20).' },
      { name: 'Lot Number', note: 'Carried in the UDI production identifier where applicable (21 CFR 801.20).' },
    ],
    regulatoryMarks: ['UDI', 'Rx Only'],
    warnings: [
      'Federal law restricts this device to sale by or on the order of a physician.',
      'Single use only — do not reuse, reprocess, or re-sterilize.',
      'Read all instructions and warnings before use.',
    ],
    countrySpecific: [
      'GUDID (Global Unique Device Identification Database) submission required.',
      'There is no FDA rule that requires a 510(k) or PMA number on the label; implying official approval can even be misleading.',
      'English labeling required; foreign-language additions are permitted.',
    ],
  },
  {
    country: 'UK',
    authority: 'MHRA',
    fullName: 'Medicines and Healthcare products Regulatory Agency',
    framework: 'UK MDR 2002 / UKCA Marking',
    summary: "Post-Brexit, the UK follows its own MDR 2002 framework. Devices must carry a UKCA or CE mark (CE is still accepted in Great Britain for now) and list a UK Responsible Person for manufacturers based outside the UK.",
    requiredFields: [
      { name: 'Manufacturer', note: 'Full name and registered business address.' },
      { name: 'UKCA or CE marking', note: 'UKCA marking, or CE marking while it is still accepted in Great Britain.' },
      { name: 'UK Responsible Person', note: 'UK Responsible Person details for non-UK manufacturers.' },
      { name: 'Expiry Date', note: 'Use-by date for devices with a limited life.' },
      { name: 'Lot Number', note: 'Batch or serial number, where applicable.' },
    ],
    optionalFields: [
      { name: 'UDI', note: 'Not a legal requirement in the UK yet; planned in future legislation. Often present on labels anyway.' },
      { name: 'Storage Conditions', note: 'Recommended for temperature-sensitive devices.' },
      { name: 'Sterility Type', note: 'EO, radiation, or steam sterilisation method.' },
      { name: 'Device Name', note: 'Common or trade name. Not scored in this app (no rule confirmed).' },
      { name: 'Warnings', note: 'No general rule confirmed here; follow the instructions for use.' },
    ],
    regulatoryMarks: ['UKCA or CE', 'UK Responsible Person (UKRP)'],
    warnings: [
      'For use under the supervision of a qualified healthcare professional.',
      'Keep out of reach of children.',
      'Consult Instructions for Use (IFU) before operating.',
    ],
    countrySpecific: [
      'UKCA or CE marking is needed for the Great Britain market. Northern Ireland follows its own rules.',
      'UK Responsible Person must be based in the United Kingdom.',
      'Devices must be registered with the MHRA before they are placed on the market.',
    ],
  },
  {
    country: 'India',
    authority: 'CDSCO',
    fullName: 'Central Drugs Standard Control Organisation',
    framework: 'MDR 2017 / Medical Devices Rules',
    summary: "India's Medical Devices Rules 2017 mandate registration with CDSCO. Labels must include storage conditions, manufacturing license numbers, and local importer details.",
    requiredFields: [
      { name: 'Device Name', note: 'Name of the medical device (Rule 44).' },
      { name: 'Manufacturer', note: 'Name, address, and country of origin.' },
      { name: 'Manufacturing or import licence no.', note: 'Manufacturing licence number, or import licence number for imported devices (Rule 44). One of them is enough.' },
      { name: 'Lot Number', note: 'Batch or Serial number for traceability.' },
      { name: 'Expiry Date', note: 'Manufacture and expiry dates (Rule 44). Some stable non-sterile devices may not need an expiry date.' },
      { name: 'Warnings', note: 'Warnings and single-use indication, where relevant (Rule 44).' },
    ],
    optionalFields: [
      { name: 'UDI', note: 'Planned under the Indian UDI system from a date set by CDSCO. Not a label rule today.' },
      { name: 'Net Quantity', note: 'Number of units or volume per package.' },
      { name: 'Importer Details', note: 'Indian importer name and address (for imported devices).' },
      { name: 'Storage Conditions', note: 'Storage and handling conditions, only if the device needs special storage (Rule 44).' },
    ],
    regulatoryMarks: ['Manufacturing or import licence no.'],
    warnings: [
      'Store in a cool and dry place.',
      'Keep away from direct sunlight.',
    ],
    countrySpecific: [
      'Medical devices need a manufacturing or import licence under Medical Devices Rules 2017.',
      'Label contents are listed in Rule 44 of MDR 2017.',
      'Import licence number is needed on imported devices.',
    ],
  },
  {
    country: 'Japan',
    authority: 'PMDA',
    fullName: 'Pharmaceuticals and Medical Devices Agency',
    framework: 'PMDEA / Notification 169',
    summary: "Japan requires a Marketing Authorization Holder (MAH) in Japan, and the label text must be in Japanese.",
    requiredFields: [
      { name: 'Device Name', note: 'Name of the device (PMD Act Article 63).' },
      { name: 'MAH', note: 'Name and address of the Marketing Authorization Holder in Japan.' },
      { name: 'Japanese-language label', note: 'Instructions and warnings in Japanese language.' },
      { name: 'Lot Number', note: 'Manufacturing or lot number (ロット番号).' },
      { name: 'Expiry Date', note: 'Required only for devices designated by the Minister of Health, Labour and Welfare.' },
    ],
    optionalFields: [
      { name: 'Storage Conditions', note: 'Storage temperature in Celsius; humidity conditions.' },
      { name: 'Country of Origin', note: 'Recommended for imported devices.' },
      { name: 'Sterility Statement', note: 'Required for sterile devices; optional otherwise.' },
      { name: 'UDI', note: 'GS1-standard barcode. Expected on many devices; check the current notification for your device class.' },
      { name: 'Manufacturer', note: 'Manufacturer name; foreign manufacturer details are common practice.' },
      { name: 'Warnings', note: 'Cautions and warnings in Japanese (警告事項).' },
    ],
    regulatoryMarks: ['MAH', 'Japanese Labeling'],
    warnings: [
      '本製品は医療専門家の監督下でのみ使用してください。 (Use only under medical professional supervision.)',
      '再使用禁止。 (Single use only — do not reuse.)',
      '添付の使用説明書を必ずお読みください。 (Read the attached Instructions for Use.)',
    ],
    countrySpecific: [
      'The MAH is the company in Japan that is responsible for placing the device on the market.',
      'All labeling, IFU, and packaging must be in Japanese language.',
      'An approval (承認), certification (認証) or notification number is commonly shown on labels. In this app it is a minor practice check.',
    ],
  },
];

// ── Comparison matrix data ───────────────────────────────────────────────────
const MATRIX_ROWS = [
  ['Unique Device ID (UDI)', true, false, false, true],
  ['Manufacturer Details', true, true, true, true],
  ['Batch / Lot Coding', true, true, true, true],
  ['Shelf Life / Expiry', true, true, true, true],
  ['Storage Constraints', false, false, true, false],
  ['Regional Language', false, false, false, true],
  ['Country-specific Mark', true, true, true, true],
  ['Prescription Statement', true, false, false, false],
];

// ── What's new (live updates from the official regulator sites) ──────────────
const SOURCE_ORDER = ['FDA', 'MHRA', 'CDSCO', 'PMDA'];

function friendlyError(code) {
  if (!code) return '';
  if (code === 'no_recent_device_updates_found') return 'No recent medical device update found.';
  if (code.startsWith('http_')) return 'The official site refused the request (' + code.replace('http_', 'HTTP ') + ').';
  if (code === 'timeout') return 'The official site took too long to answer.';
  return 'The official site could not be reached.';
}

function WhatsNew() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  const load = (refresh) => {
    setLoading(true);
    setFailed(false);
    fetch(`${API_URL}/updates${refresh ? '?refresh=true' : ''}`)
      .then(res => { if (!res.ok) throw new Error('bad status'); return res.json(); })
      .then(json => { setData(json); setLoading(false); })
      .catch(() => { setFailed(true); setLoading(false); });
  };

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(false); }, []);

  const items = (data && data.items) || [];
  const errors = (data && data.errors) || {};

  return (
    <section id="whats-new" className="py-20 border-b border-hairline-light">
      <div className="swiss-grid">
        <div className="col-span-12">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: '16px', flexWrap: 'wrap', marginBottom: '24px' }}>
            <div>
              <span className="text-xs-bold text-accent mb-2 block">Live from the regulators</span>
              <h2 className="text-h2">What&apos;s new</h2>
            </div>
            <button
              className="tab-item"
              style={{ padding: '10px 20px', cursor: loading ? 'wait' : 'pointer' }}
              onClick={() => load(true)}
              disabled={loading}
            >
              <span className="text-xs-bold">{loading ? 'Loading…' : 'Refresh'}</span>
            </button>
          </div>

          <p style={{ fontSize: '12px', opacity: 0.55, marginBottom: '24px' }}>
            Links go to the official FDA, MHRA, CDSCO and PMDA websites only.
            {data && data.ai ? ' Two-line summaries are written by AI from the official page; check the link before relying on them.' : ''}
            {data && data.updated_at ? ` Updated ${data.updated_at}${data.cached ? ' (saved copy)' : ''}.` : ''}
          </p>

          {loading && !data && <p style={{ opacity: 0.6 }}>Loading the latest updates. This can take up to a minute the first time.</p>}
          {failed && <p style={{ color: '#b42318' }}>Could not load updates right now. Press Refresh to try again.</p>}

          {SOURCE_ORDER.map(id => {
            const group = items.filter(i => i.source === id);
            if (!group.length && !errors[id]) return null;
            const name = group.length ? group[0].source_name : ((data.sources || []).find(s => s.id === id) || {}).name || id;
            return (
              <div key={id} style={{ marginBottom: '28px' }}>
                <span className="text-xs-bold block" style={{ marginBottom: '10px' }}>{name}</span>
                {group.map((it, i) => (
                  <div key={i} style={{ padding: '14px 0', borderTop: '1px solid var(--color-border)' }}>
                    <a href={it.url} target="_blank" rel="noopener noreferrer"
                       style={{ fontWeight: 700, color: 'var(--color-accent)', textDecoration: 'none', lineHeight: 1.5 }}>
                      {it.title}
                    </a>
                    {it.date && <span style={{ marginLeft: '10px', fontSize: '12px', opacity: 0.5 }}>{it.date}</span>}
                    <p style={{ fontSize: '14px', opacity: 0.7, lineHeight: 1.6, marginTop: '6px' }}>{it.summary}</p>
                  </div>
                ))}
                {!group.length && <p style={{ fontSize: '13px', opacity: 0.55, borderTop: '1px solid var(--color-border)', paddingTop: '12px' }}>{friendlyError(errors[id])}</p>}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

// ── Ask the regulations (answers only from the app's rules, with sources) ────
const EXAMPLE_QUESTIONS = [
  'Is a lot number required on a Japanese label?',
  'What does the MHRA do and what is UKCA marking?',
  'How is PMDA different from the FDA?',
  'What is new from the regulators this week?',
];

function AskRegulations() {
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [failed, setFailed] = useState(false);

  const send = (text) => {
    const q = (text !== undefined ? text : question).trim();
    if (q.length < 3 || busy) return;
    setQuestion(q);
    setBusy(true);
    setFailed(false);
    setResult(null);
    fetch(`${API_URL}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q }),
    })
      .then(res => { if (!res.ok) throw new Error('bad status'); return res.json(); })
      .then(json => { setResult(json); setBusy(false); })
      .catch(() => { setFailed(true); setBusy(false); });
  };

  return (
    <section id="ask-regulations" className="py-20 border-b border-hairline-light">
      <div className="swiss-grid">
        <div className="col-span-8">
          <span className="text-xs-bold text-accent mb-2 block">Ask the regulations</span>
          <h2 className="text-h2 mb-6">Quick question about a label rule?</h2>
          <p style={{ fontSize: '12px', opacity: 0.55, marginBottom: '20px' }}>
            Ask about the FDA, MHRA, CDSCO or PMDA, their label rules, the comparison table or the latest updates.
            Answers use this page&apos;s rules first and show their sources. Short general background may be added
            and is marked. Questions about other topics are declined. This is not legal advice.
          </p>
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginBottom: '14px' }}>
            <input
              type="text"
              value={question}
              maxLength={300}
              placeholder="For example: Is an expiry date required in India?"
              onChange={e => setQuestion(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') send(); }}
              style={{ flex: '1 1 320px', padding: '12px 14px', border: '1px solid var(--color-border)', fontSize: '14px' }}
            />
            <button className="tab-item" style={{ padding: '10px 24px', cursor: busy ? 'wait' : 'pointer' }}
                    onClick={() => send()} disabled={busy}>
              <span className="text-xs-bold">{busy ? 'Thinking…' : 'Ask'}</span>
            </button>
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '24px' }}>
            {EXAMPLE_QUESTIONS.map(q => (
              <button key={q} onClick={() => send(q)} disabled={busy}
                      style={{ fontSize: '12px', padding: '6px 12px', border: '1px solid var(--color-border)', background: 'transparent', cursor: 'pointer' }}>
                {q}
              </button>
            ))}
          </div>

          {failed && <p style={{ color: '#b42318' }}>Could not reach the server. Try again in a moment.</p>}
          {result && result.error && <p style={{ color: '#b42318' }}>{result.message || 'Could not answer right now.'}</p>}
          {result && result.answer && (
            <div style={{ padding: '20px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
              <p style={{ fontSize: '15px', lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{result.answer}</p>
              {result.general && (
                <p style={{ marginTop: '12px', fontSize: '12px', color: '#b54708' }}>
                  Part of this answer is general background, not taken from this app&apos;s rules. Check the regulator&apos;s own website.
                </p>
              )}
              {result.sources && result.sources.length > 0 && (
                <div style={{ marginTop: '16px' }}>
                  <span className="text-xs-bold block" style={{ marginBottom: '8px' }}>Sources used</span>
                  {result.sources.map(s => (
                    <p key={s.id} style={{ fontSize: '13px', lineHeight: 1.6, marginBottom: '6px' }}>
                      <strong>{s.country}</strong> · {s.title}
                      {s.reference && s.url && (
                        <span>{' · '}<a href={s.url} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--color-accent)' }}>{s.reference}</a></span>
                      )}
                      {s.reference && !s.url && <span>{' · '}{s.reference}</span>}
                      {s.kind === 'rule' && !s.confirmed && <span style={{ marginLeft: '8px', fontSize: '11px', color: '#b54708' }}>Source not verified</span>}
                    </p>
                  ))}
                </div>
              )}
              {result.sources && result.sources.length === 0 && !result.general && (
                <p style={{ marginTop: '12px', fontSize: '12px', opacity: 0.55 }}>No specific rule or page section was cited for this answer.</p>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

export default function Regulations() {
  const navigate = useNavigate();
  const [active, setActive] = useState('USA');
  const reg = REGULATIONS.find(r => r.country === active);
  const routerLocation = useLocation();

  useEffect(() => { window.scrollTo(0, 0); }, []);

  useEffect(() => {
    const { country, scrollTo } = routerLocation.state || {};
    if (country) setActive(country);
    if (scrollTo) {
      // Wait for the page to fully paint before scrolling
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          document.getElementById(scrollTo)?.scrollIntoView({ behavior: 'smooth' });
        });
      });
    }
  }, [routerLocation.state]);

  return (
    <div className="reg-site">
      <div className="utility-bar">
        Regulatory Reference &middot; Summary of label rules
      </div>

      <Navbar />

      <header className="reg-hero py-24 border-b border-hairline-light bg-surface">
        <div className="swiss-grid">
          <div className="col-span-8">
            <span className="text-xs-bold text-accent mb-4 block">Regulatory Reference Library</span>
            <h1 className="text-h1 mb-8">Medical Device Label Standards.</h1>
            <p className="text-lead opacity-70 max-w-2xl">
              Labeling requirements for 4 jurisdictions, summarised from FDA, MHRA, CDSCO and PMDA sources.
              This page is a study aid and is not legal advice. Always check the regulator&apos;s own website.
            </p>
          </div>
        </div>
      </header>

      <AskRegulations />

      <WhatsNew />

      {/* Country Tabs */}
      <section id="country-tabs" className="reg-selection py-20 border-b border-hairline-light">
        <div className="swiss-grid">
          <div className="col-span-12">
            <div className="country-tabs">
              {REGULATIONS.map(r => (
                <button
                  key={r.country}
                  className={`tab-item ${active === r.country ? 'active' : ''}`}
                  onClick={() => setActive(r.country)}
                >
                  <span className="text-xs-bold block mb-2">{r.country}</span>
                  <span className="tab-auth">{r.authority}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Details */}
      <section id="reg-details" className="reg-details section-padding">
        <div className="swiss-grid mb-24">
          <div className="col-span-4">
            <span className="text-xs-bold text-accent mb-2 block">Authority Metadata</span>
            <h2 className="text-h2 mb-6">{reg.authority}</h2>
            <p className="font-mono text-xs opacity-50 mb-10 uppercase tracking-widest">{reg.fullName}</p>
            <div className="framework-box p-6 border-2 border-text mb-8">
              <span className="text-xs-bold">Active Framework</span>
              <p className="text-lg font-bold mt-2">{reg.framework}</p>
            </div>

            {/* Regulatory Marks */}
            <div className="framework-box p-6 border border-text mb-8">
              <span className="text-xs-bold mb-4 block">Regulatory Marks</span>
              {reg.regulatoryMarks.map((m, i) => (
                <div key={i} style={{
                  display: 'inline-block', margin: '4px 4px 4px 0',
                  padding: '4px 12px', border: '1px solid var(--color-accent)',
                  fontSize: '12px', fontWeight: 700, color: 'var(--color-accent)',
                }}>
                  {m}
                </div>
              ))}
            </div>

            {/* Warnings */}
            <div className="framework-box p-6 border border-text">
              <span className="text-xs-bold mb-4 block">Standard Warnings</span>
              {reg.warnings.map((w, i) => (
                <p key={i} style={{ fontSize: '12px', opacity: 0.65, lineHeight: 1.6, marginBottom: '8px' }}>
                  ⚠ {w}
                </p>
              ))}
            </div>
          </div>

          <div className="col-span-7 col-start-6">
            <h3 className="text-h3 mb-6">Legislative Summary</h3>
            <p className="text-lead mb-12 leading-relaxed">{reg.summary}</p>

            {/* Country-specific requirements */}
            <div style={{ marginBottom: '40px', padding: '24px', background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>
              <span className="text-xs-bold mb-4 block text-accent">Country-Specific Requirements</span>
              {reg.countrySpecific.map((r, i) => (
                <div key={i} style={{ display: 'flex', gap: '10px', marginBottom: '10px', fontSize: '14px', lineHeight: 1.6 }}>
                  <i className="ti ti-arrow-right" style={{ color: 'var(--color-accent)', flexShrink: 0, marginTop: '2px' }}></i>
                  <span>{r}</span>
                </div>
              ))}
            </div>

            {/* Required fields */}
            <h4 className="text-xs-bold mb-6 block">Required Label Fields</h4>
            <div className="ledger-wrap border-t border-text">
              {reg.requiredFields.map((f, i) => (
                <div key={i} className="ledger-entry grid grid-cols-12 py-8 border-b border-hairline-light">
                  <div className="col-span-4">
                    <span className="text-xs-bold text-accent mb-1 block">Required</span>
                    <span className="text-xl font-bold">{f.name}</span>
                  </div>
                  <div className="col-span-8">
                    <span className="text-xs-bold opacity-30 mb-1 block">Verification Logic</span>
                    <p className="text-sm font-medium opacity-60 leading-relaxed">{f.note}</p>
                  </div>
                </div>
              ))}
            </div>

            {/* Optional fields */}
            <h4 className="text-xs-bold mb-6 block" style={{ marginTop: '40px' }}>Optional Label Fields</h4>
            <div className="ledger-wrap border-t border-text">
              {reg.optionalFields.map((f, i) => (
                <div key={i} className="ledger-entry grid grid-cols-12 py-8 border-b border-hairline-light">
                  <div className="col-span-4">
                    <span className="text-xs-bold opacity-40 mb-1 block">Optional</span>
                    <span className="text-xl font-bold">{f.name}</span>
                  </div>
                  <div className="col-span-8">
                    <span className="text-xs-bold opacity-30 mb-1 block">Notes</span>
                    <p className="text-sm font-medium opacity-60 leading-relaxed">{f.note}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Cross-Jurisdiction Matrix */}
      <section className="reg-matrix py-32" style={{ backgroundColor: '#F0F2F4', color: 'var(--color-text)' }}>
        <div className="swiss-grid mb-20">
          <div className="col-span-6">
            <h2 className="text-h2 mb-6">Cross-Jurisdiction Matrix</h2>
            <p className="text-lead opacity-60">Which label items each country requires, as far as this app has confirmed. A dash means not required, or not confirmed.</p>
          </div>
        </div>
        <div className="swiss-grid mb-20">
          <div className="col-span-12 overflow-x-auto">
            <table className="matrix-ledger w-full border-collapse" style={{ tableLayout: 'fixed' }}>
              <colgroup>
                <col style={{ width: '40%' }} />
                <col style={{ width: '15%' }} />
                <col style={{ width: '15%' }} />
                <col style={{ width: '15%' }} />
                <col style={{ width: '15%' }} />
              </colgroup>
              <thead>
                <tr className="border-b border-text/20">
                  <th className="py-6 text-left text-xs-bold opacity-30">Parameter Name</th>
                  <th className="py-6 text-center text-xs-bold">USA</th>
                  <th className="py-6 text-center text-xs-bold">UK</th>
                  <th className="py-6 text-center text-xs-bold">INDIA</th>
                  <th className="py-6 text-center text-xs-bold">JAPAN</th>
                </tr>
              </thead>
              <tbody>
                {MATRIX_ROWS.map(([f, ...vals], i) => (
                  <tr key={i} className="border-b border-hairline-light hover:bg-white transition-all">
                    <td className="py-6 font-bold">{f}</td>
                    {vals.map((v, j) => (
                      <td key={j} className="py-6 text-center text-2xl">
                        {v ? <i className="ti ti-check text-accent"></i> : <i className="ti ti-minus opacity-20"></i>}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Comparison Summary Table */}
        <div className="swiss-grid">
          <div className="col-span-12">
            <h3 className="text-xs-bold mb-10" style={{ color: 'rgba(42,52,57,0.4)' }}>Authority Comparison Summary</h3>
            <table className="matrix-ledger w-full border-collapse">
              <thead>
                <tr className="border-b border-hairline-light">
                  <th className="py-6 text-left text-xs-bold opacity-30">Country</th>
                  <th className="py-6 text-left text-xs-bold opacity-30">Regulatory Mark</th>
                  <th className="py-6 text-left text-xs-bold opacity-30">Unique Requirement</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['USA', 'UDI, Rx Only', 'UDI on most devices; Rx statement on prescription devices'],
                  ['UK', 'UKCA or CE, UKRP', 'UK Responsible Person for manufacturers outside the UK'],
                  ['India', 'License Numbers', 'Manufacturing or import licence number on the label'],
                  ['Japan', 'MAH', 'Japanese-language label and the MAH in Japan'],
                ].map(([country, mark, req], i) => (
                  <tr key={i} className="border-b border-hairline-light hover:bg-white transition-all">
                    <td className="py-6 font-bold">{country}</td>
                    <td className="py-6" style={{ color: 'var(--color-accent)', fontWeight: 700 }}>{mark}</td>
                    <td className="py-6 opacity-60 text-sm">{req}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <footer className="footer bg-white border-t-2 border-text pt-24 pb-12">
        <div className="swiss-grid pb-24 border-b border-hairline-light">
          <div className="col-span-12 text-center">
            <div className="logo-group inline-flex items-center gap-2 mb-8 cursor-pointer" onClick={() => navigate('/')}>
              <div className="wordmark-box small">M</div>
              <span className="wordmark-text small">MEDLABEL<span className="wordmark-light">VERIFY</span></span>
            </div>
            <p className="footer-mini-bio">The institutional standard for medical device compliance.</p>
            <div className="flex justify-center gap-12 footer-nav-mini">
              <span onClick={() => navigate('/')}>Home</span>
              <span onClick={() => navigate('/regulations')}>Standards</span>
              <span onClick={() => navigate('/help')}>Documentation</span>
            </div>
          </div>
        </div>
        <div className="swiss-grid pt-12">
          <div className="col-span-12 text-center text-xs-bold opacity-40">
            &copy; 2026 MedLabel Verify INC. Precision compliance technology.
          </div>
        </div>
      </footer>
    </div>
  );
}