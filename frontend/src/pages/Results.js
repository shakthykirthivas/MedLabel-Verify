import React, { useEffect, useState } from 'react';
import { useLocation, useSearchParams, useNavigate } from 'react-router-dom';
import Navbar from '../components/Navbar';
import './Results.css';
import { API_URL } from '../config';
const FULL_NAMES = { USA: 'United States', UK: 'United Kingdom', India: 'India', Japan: 'Japan' };

const REGULATORY_MARKS = {
  USA: ['UDI', 'Rx Only'],
  UK: ['UKCA', 'UK Responsible Person (UKRP)'],
  India: ['Manufacturing License No.', 'Import License No.', 'CDSCO Registration'],
  Japan: ['MAH', 'Japanese Labeling'],
};

const DEVICE_DB = {
  'Thermometer': {
    name: 'Thermometer', category: 'Diagnostic',
    description: 'A medical device used to measure body temperature. Available in digital, infrared, and mercury variants for clinical and home use.',
    image_url: '/images/devices/thermometer.jpg',
  },
  'Syringe': {
    name: 'Syringe', category: 'Injection Device',
    description: 'A simple pump consisting of a plunger that fits tightly within a cylindrical tube, used for injecting or withdrawing fluids.',
    image_url: '/images/devices/syringe.jpg',
  },
  'Blood Pressure Monitor': {
    name: 'Blood Pressure Monitor', category: 'Diagnostic',
    description: 'A medical device used to measure blood pressure, consisting of an inflatable cuff to collapse and release the artery under the cuff in a controlled way.',
    image_url: '/images/devices/blood_pressure_monitor.jpg',
  },
  'Pulse Oximeter': {
    name: 'Pulse Oximeter', category: 'Monitoring',
    description: "A non-invasive method for monitoring a person's oxygen saturation and pulse rate. Commonly used for patients in clinical settings.",
    image_url: '/images/devices/pulse_oximeter.jpg',
  },
  'Stethoscope': {
    name: 'Stethoscope', category: 'Diagnostic',
    description: 'An acoustic medical device used for auscultation, for listening to internal sounds of a human or animal body such as heart and breath sounds.',
    image_url: '/images/devices/stethoscope.jpg',
  },
  'Glucometer': {
    name: 'Glucometer', category: 'Diagnostic',
    description: 'A medical device for determining the concentration of glucose in the blood. Used by patients with diabetes to self-monitor blood glucose levels.',
    image_url: '/images/devices/glucometer.jpg',
  },
  'Nebulizer': {
    name: 'Nebulizer', category: 'Respiratory',
    description: 'A drug delivery device used to administer medication in the form of a mist inhaled into the lungs, used for treating asthma and COPD.',
    image_url: '/images/devices/nebulizer.jpg',
  },
  'ECG Machine': {
    name: 'ECG Machine', category: 'Cardiac Monitoring',
    description: 'An electrocardiogram machine that records the electrical activity of the heart over a period of time using electrodes placed on the skin.',
    image_url: '/images/devices/ecg_machine.jpg',
  },
  'Defibrillator': {
    name: 'Defibrillator', category: 'Emergency',
    description: 'A device that gives a high energy electric shock to the heart through the chest wall to a person in cardiac arrest.',
    image_url: '/images/devices/defibrillator.jpg',
  },
  'Infusion Pump': {
    name: 'Infusion Pump', category: 'Drug Delivery',
    description: "A medical device that delivers fluids, such as nutrients and medications, into a patient's body in controlled amounts.",
    image_url: '/images/devices/infusion_pump.jpg',
  },
  'Surgical Mask': {
    name: 'Surgical Mask', category: 'PPE',
    description: 'A loose-fitting, disposable device that creates a physical barrier between the mouth and nose of the wearer and potential contaminants in the immediate environment.',
    image_url: '/images/devices/surgical_mask.jpg',
  },
  'Wheelchair': {
    name: 'Wheelchair', category: 'Mobility Aid',
    description: 'A wheeled mobility device in which the user sits, for use by people for whom walking is difficult or impossible due to illness, injury, or disability.',
    image_url: '/images/devices/wheelchair.jpg',
  },
  'Hearing Aid': {
    name: 'Hearing Aid', category: 'Auditory',
    description: 'A small electronic device worn in or behind the ear to make some sounds louder so a person with hearing loss can listen, communicate, and participate more fully in daily activities.',
    image_url: '/images/devices/hearing_aid.jpg',
  },
  'MRI Machine': {
    name: 'MRI Machine', category: 'Imaging',
    description: 'A large tube-shaped machine that uses a magnetic field and radio waves to create detailed images of the organs and tissues within the body.',
    image_url: '/images/devices/mri_machine.jpg',
  },
  'X-Ray Machine': {
    name: 'X-Ray Machine', category: 'Imaging',
    description: 'A medical imaging device that uses X-ray radiation to produce images of the internal structures of the body, primarily bones and dense tissues.',
    image_url: '/images/devices/x_ray_machine.jpg',
  },
};

export default function Results() {
  const location = useLocation();
  const navigate = useNavigate();
  const [params] = useSearchParams();

  const query = params.get('q');
  const file = location.state?.file ?? null;
  const device = location.state?.device ?? '';

  useEffect(() => {
    window.scrollTo(0, 0);
    if (!query && !file) navigate('/', { replace: true });
  }, [query, file, navigate]);

  if (!query && !file) return null;

  return (
    <div className="results-site">
      <div className="utility-bar">
        Internal Audit Protocol 0x8F2A &middot; Confidential Regulatory Output
      </div>
      <Navbar />
      <main className="results-content">
        {query ? <SearchBlock query={query} /> : <UploadBlock file={file} device={device} />}
      </main>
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
            &copy; 2026 MedLabel Verify INC. All rights reserved. Precision compliance technology. Zurich, Switzerland.
          </div>
        </div>
      </footer>
    </div>
  );
}

function SearchBlock({ query }) {
  const [requirements, setRequirements] = useState(null);
  const [reqError, setReqError] = useState(null);

  useEffect(() => {
    fetch(`${API_URL}/requirements`)
      .then(r => {
        if (!r.ok) throw new Error(`Server error: ${r.status}`);
        return r.json();
      })
      .then(setRequirements)
      .catch(err => setReqError(err.message));
  }, []);

  const device = DEVICE_DB[query] || DEVICE_DB[
    Object.keys(DEVICE_DB).find(k => k.toLowerCase() === query.toLowerCase())
  ];

  if (!device) {
    return (
      <ErrorScreen msg={`"${query}" was not found in the device registry. Please search for a supported medical device.`} />
    );
  }

  const countries = ['USA', 'UK', 'India', 'Japan'];

  if (reqError) {
    return <ErrorScreen msg={`Could not load the requirements list: ${reqError}`} />;
  }
  if (!requirements) return <LoadingScreen label="Loading requirements..." />;

  return (
    <div className="view-container">
      <section className="summary-hero py-24 border-b border-hairline-light bg-surface">
        <div className="swiss-grid items-center">
          <div className="col-span-7">
            <span className="text-xs-bold text-accent mb-4 block">Device Metadata</span>
            <h1 className="text-h2 mb-8">{device.name}</h1>
            <p className="text-lead mb-12">{device.description}</p>
            <div className="flex gap-4">
              <span className="eyebrow-tag">{device.category}</span>
              <span className="eyebrow-tag dark">Class: Verified</span>
            </div>
          </div>
          <div className="col-span-4 col-start-9">
            <div className="device-frame">
              <img
                src={device.image_url}
                alt={device.name}
                onError={e => { e.target.src = '/images/devices/placeholder.jpg'; e.target.onerror = null; }}
              />
            </div>
            <button className="btn-primary w-full mt-10" onClick={() => window.print()}>
              Generate Compliance PDF
            </button>
          </div>
        </div>
      </section>

      <section className="regional-grid py-32">
        <div className="swiss-grid mb-20">
          <div className="col-span-12">
            <h2 className="text-h2 mb-4">Regulatory Requirements</h2>
            <p className="text-lead opacity-60">Mandatory labeling fields as dictated by national authorities.</p>
          </div>
        </div>
        <div className="swiss-grid">
          {countries.map(c => (
            <div key={c} className="col-span-3 card-jurisdiction">
              <div className="card-header">
                <span className="flag-icon"><i className="ti ti-world"></i></span>
                <span className="text-xs-bold">{FULL_NAMES[c]}</span>
              </div>
              <ul className="field-list">
                {((requirements[c] && requirements[c].required) || []).map((f, i) => (
                  <li key={i}><i className="ti ti-check"></i> {f}</li>
                ))}
              </ul>
              <div style={{ padding: '16px 0 8px', borderTop: '1px solid var(--color-border)', marginTop: '16px' }}>
                <span style={{ fontSize: '10px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.1em', opacity: 0.5 }}>
                  Regulatory Marks
                </span>
                {REGULATORY_MARKS[c].map((m, i) => (
                  <div key={i} style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-accent)', marginTop: '6px' }}>
                    <i className="ti ti-shield-check" style={{ marginRight: '6px' }}></i>{m}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

// Must match MAX_UPLOAD_MB on the server (10 unless changed there).
const MAX_UPLOAD_MB = 10;

function UploadBlock({ file, device }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [explainFor, setExplainFor] = useState(null);
  const [reportBusy, setReportBusy] = useState(false);
  const [reportError, setReportError] = useState('');

  useEffect(() => {
    // Check size and type here first, so a wrong file is refused at once without being uploaded.
    const tooBig = file && file.size > MAX_UPLOAD_MB * 1024 * 1024;
    const lowerName = ((file && file.name) || '').toLowerCase();
    const okKind = /\.(jpe?g|png|webp|tiff?|pdf)$/.test(lowerName);
    if (tooBig || !okKind) {
      setError(tooBig
        ? `This file is too large. The limit is ${MAX_UPLOAD_MB} MB; please upload a smaller file or a lower-resolution photo.`
        : 'This file type is not supported. Please upload a JPG, PNG, WebP, TIFF or PDF file.');
      setLoading(false);
      return undefined;
    }
    const form = new FormData();
    form.append('file', file);
    if (device) form.append('device', device);
    fetch(`${API_URL}/upload`, { method: 'POST', body: form })
      .then(async r => {
        if (!r.ok) {
          // The server explains the problem in plain words (too large, wrong type, empty file ...).
          let detail = '';
          try { const body = await r.json(); if (typeof body.detail === 'string') detail = body.detail; } catch (e) { /* not JSON */ }
          throw new Error(detail || `Server error: ${r.status} ${r.statusText}`);
        }
        return r.json();
      })
      .then(json => {
        if (json.error) throw new Error(json.error);
        setData(json);
      })
      .catch((err) => {
        console.error('Upload failed:', err);
        setError(err instanceof TypeError
          ? 'Could not reach the server. Check your internet connection and try again (the server may be waking up).'
          : err.message);
      })
      .finally(() => setLoading(false));
    return undefined;
  }, [file, device]);

  if (loading) return <LoadingScreen label="Extracting institutional data..." />;
  if (error) return <ErrorScreen msg={error} />;
  if (!data) return <ErrorScreen msg="No data received from the server." />;
  if (!data.best_match) {
    return <ErrorScreen msg="No text could be read from this image. Please try a sharper, well-lit photo of the label, or upload the PDF." />;
  }

  const { extracted_fields, compliance, best_match } = data;
  const countries = ['USA', 'UK', 'India', 'Japan'];
  const confidence = data.confidence || {};
  const explanations = data.explanations || {};
  const explainCountry = explainFor || best_match;
  const countryRules = explanations[explainCountry] || [];
  const rulesForField = (f) => countryRules.filter(
    r => r.status === 'fail' && (Array.isArray(r.field) ? r.field.includes(f) : r.field === f));
  const manualRules = countryRules.filter(r => r.status === 'manual');
  const ocr = data.engine && data.engine.ocr;
  const fieldRows = [
    'Device Name', 'Manufacturer', 'UDI', 'Lot Number',
    'Expiry Date', 'Warnings', 'Storage Conditions', 'MAH',
    'UK Responsible Person', 'License Numbers', 'Rx Only',
    'UKCA Mark', 'CE Mark',
  ];

  // Real PDF report: the scan result goes to the backend, which builds the PDF.
  const downloadReport = () => {
    if (reportBusy) return;
    setReportBusy(true);
    setReportError('');
    const { raw_text, ...result } = data;
    fetch(`${API_URL}/report`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...result, file_name: file && file.name ? file.name : undefined }),
    })
      .then(res => { if (!res.ok) throw new Error('The report could not be built.'); return res.blob(); })
      .then(blob => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = data.scan_id ? `medlabel-report-${data.scan_id}.pdf` : 'medlabel-report.pdf';
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
      })
      .catch(err => setReportError(err.message || 'The report could not be built.'))
      .finally(() => setReportBusy(false));
  };

  const bestManual = compliance[best_match].manual_check || [];
  const bestPct = compliance[best_match].percentage;
  const verdict = bestPct >= 80 ? 'PASS' : bestPct >= 50 ? 'PARTIAL' : 'FAIL';
  const verdictColor = bestPct >= 80 ? 'var(--color-success)' : bestPct >= 50 ? 'var(--color-warning)' : 'var(--color-error)';

  return (
    <div className="view-container">
      <section className="compliance-hero py-24 border-b border-hairline-light bg-surface">
        <div className="swiss-grid items-center">
          <div className="col-span-7">
            <span className="text-xs-bold text-accent mb-4 block">Institutional Audit Report</span>
            <h1 className="text-h1 mb-8">
              <span className="text-accent">{bestPct}%</span> Compliant.
            </h1>
            <p className="text-lead mb-12">
              The submitted label has been scanned against global regulatory frameworks.
              Best match found for <span className="font-bold">{FULL_NAMES[best_match]}</span>.
              {data.device && <> Checked against the requirements for <span className="font-bold">{data.device}</span>.</>}
            </p>
            {bestManual.length > 0 && (
              <p className="text-lead mb-12" style={{ fontSize: '14px', opacity: 0.7 }}>
                {bestManual.length} requirement{bestManual.length > 1 ? 's' : ''} cannot be verified
                automatically and need a manual check: {bestManual.join(', ')}.
                The percentage covers only the fields that could be checked.
              </p>
            )}
            {ocr && (
              <p className="text-lead mb-12" style={{ fontSize: '14px', opacity: 0.7 }}>
                Read with {ocr.source === 'llamaparse' ? `LlamaParse (${ocr.tier})` : 'Tesseract'}
                {ocr.note ? ` - ${ocr.note}` : ''}.
                {ocr.cached ? ' This file was scanned before, so a saved copy was used and no credits were spent.' : ''}
              </p>
            )}
            <div className="flex gap-12">
              <div className="kpi-mini">
                <span className="kpi-label">Verdict</span>
                <span className="kpi-value" style={{ color: verdictColor }}>{verdict}</span>
              </div>
              <div className="kpi-mini">
                <span className="kpi-label">Best Match</span>
                <span className="kpi-value" style={{ fontSize: '32px' }}>{best_match}</span>
              </div>
              <div className="kpi-mini">
                <span className="kpi-label">Fields Detected</span>
                <span className="kpi-value">
  {fieldRows.filter(f => extracted_fields[f] && extracted_fields[f].trim()).length}/{fieldRows.length}
</span>
              </div>
            </div>
          </div>
          <div className="col-span-4 col-start-9">
            <div className="audit-sidebar">
              <h3 className="text-xs-bold mb-8">Regional Breakdown</h3>
              <div className="breakdown-list">
                {countries.map(c => (
                  <div key={c} className="breakdown-item">
                    <span className="country-code" style={{ fontWeight: c === best_match ? 900 : 600 }}>{c}</span>
                    <div className="progress-track">
                      <div
                        className="progress-fill"
                        style={{
                          width: `${compliance[c].percentage}%`,
                          background: c === best_match ? 'var(--color-accent)' : 'var(--color-text)',
                        }}
                      ></div>
                    </div>
                    <span className="percentage-val">{compliance[c].percentage}%</span>
                  </div>
                ))}
              </div>
              <button className="btn-primary w-full mt-10" onClick={downloadReport} disabled={reportBusy}>
                {reportBusy ? 'Building report…' : 'Download compliance report (PDF)'}
              </button>
              {reportError && <p style={{ color: '#b42318', fontSize: '12px', marginTop: '8px' }}>{reportError}</p>}
            </div>
          </div>
        </div>
      </section>

      <ScannedImage url={data.image_url} file={file} scanId={data.scan_id} />

      <UdiCheck check={data.udi_check} />

      <SymbolsBlock symbols={data.symbols} />

      <section className="py-20 border-b border-hairline-light bg-surface">
        <div className="swiss-grid mb-16">
          <div className="col-span-12">
            <h2 className="text-h2 mb-4">Country Compliance Summary</h2>
            <p className="text-lead opacity-60">Found and missing labels per jurisdiction.</p>
          </div>
        </div>
        <div className="swiss-grid">
          {countries.map(c => {
            const s = compliance[c];
            return (
              <div key={c} className="col-span-3 card-jurisdiction">
                <div className="card-header">
                  <span className="flag-icon"><i className="ti ti-world"></i></span>
                  <span className="text-xs-bold">{c} — {s.percentage}%</span>
                  {c === best_match && (
                    <span style={{
                      marginLeft: 'auto', fontSize: '10px', fontWeight: 800,
                      background: 'var(--color-accent)', color: 'white',
                      padding: '2px 8px', letterSpacing: '0.05em'
                    }}>BEST MATCH</span>
                  )}
                </div>
                <div style={{ padding: '0 0 8px' }}>
                  <p style={{ fontSize: '11px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.1em', color: 'var(--color-success)', marginBottom: '8px' }}>
                    Found ({s.found.length})
                  </p>
                  <ul className="field-list" style={{ marginBottom: '16px' }}>
                    {s.found.map((f, i) => (
                      <li key={i}><i className="ti ti-check" style={{ color: 'var(--color-success)' }}></i> {f}</li>
                    ))}
                  </ul>
                  {(s.manual_check || []).length > 0 && (
                    <>
                      <p style={{ fontSize: '11px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.1em', color: 'var(--color-warning)', marginBottom: '8px' }}>
                        Manual check ({s.manual_check.length})
                      </p>
                      <ul className="field-list" style={{ marginBottom: '16px' }}>
                        {s.manual_check.map((f, i) => (
                          <li key={i} style={{ opacity: 0.8 }}>
                            <i className="ti ti-eye" style={{ color: 'var(--color-warning)' }}></i> {f}
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                  {s.missing.length > 0 && (
                    <>
                      <p style={{ fontSize: '11px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.1em', color: 'var(--color-error)', marginBottom: '8px' }}>
                        Missing ({s.missing.length})
                      </p>
                      <ul className="field-list">
                        {s.missing.map((f, i) => (
                          <li key={i} style={{ opacity: 0.6 }}>
                            <i className="ti ti-x" style={{ color: 'var(--color-error)' }}></i> {f}
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="ledger-section py-32">
        <div className="swiss-grid mb-20">
          <div className="col-span-12">
            <h2 className="text-h2 mb-4">Field Verification Ledger</h2>
            <p className="text-lead opacity-60">Deterministic results for each required parameter.</p>
            <div style={{ marginTop: '16px', display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              <span style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', opacity: 0.6 }}>
                Explain the rules for
              </span>
              {countries.map(c => (
                <button
                  key={c}
                  onClick={() => setExplainFor(c)}
                  style={{
                    padding: '6px 14px', fontSize: '12px', fontWeight: 800, cursor: 'pointer',
                    border: '1px solid var(--color-text)',
                    background: c === explainCountry ? 'var(--color-text)' : 'transparent',
                    color: c === explainCountry ? 'white' : 'var(--color-text)',
                  }}
                >{c}</button>
              ))}
            </div>
          </div>
        </div>
        <div className="swiss-grid">
          <div className="col-span-12 border-t border-text">
            <div className="ledger-header grid grid-cols-12 py-6">
              <div className="col-span-4">Parameter Name</div>
              <div className="col-span-2">Verification</div>
              <div className="col-span-6">Extracted Value / Feedback</div>
            </div>
            {fieldRows.map((f, i) => {
              const val = extracted_fields[f];
              const found = val && val.trim();
              return (
                <div key={i} className="ledger-row grid grid-cols-12 py-10 border-t border-hairline-light items-center">
                  <div className="col-span-4 font-heading font-bold text-2xl">{f}</div>
                  <div className="col-span-2">
                    <span className={`pill-status ${found ? 'valid' : 'missing'}`}>
                      {found ? 'Valid' : 'Missing'}
                    </span>
                  </div>
                  <div className="col-span-6">
                    <div className="font-mono text-sm opacity-60">
                      {found ? val : 'REDACTED: Field could not be located on target surface.'}
                    </div>
                    {found && confidence[f] && <ConfidenceBadge level={confidence[f]} />}
                    {!found && <WhyPanel rules={rulesForField(f)} country={explainCountry} />}
                  </div>
                </div>
              );
            })}
            {manualRules.length > 0 && (
              <div className="py-10 border-t border-hairline-light">
                <details>
                  <summary style={{ cursor: 'pointer', fontSize: '13px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                    Check these by eye for {explainCountry} ({manualRules.length})
                  </summary>
                  {manualRules.map(r => <RuleDetails key={r.id} rule={r} />)}
                </details>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

const SEVERITY_COLORS = { critical: 'var(--color-error)', major: 'var(--color-warning)', minor: 'var(--color-text)' };

const CONFIDENCE = {
  high:   { label: 'High confidence',   color: 'var(--color-success)', hint: 'Two readers found this and agree.' },
  medium: { label: 'Medium confidence', color: 'var(--color-warning)', hint: 'Only one reader found this.' },
  low:    { label: 'Low confidence',    color: 'var(--color-error)',   hint: 'The readers disagree. Check the label.' },
};

function ConfidenceBadge({ level }) {
  const c = CONFIDENCE[level];
  if (!c) return null;
  return (
    <span title={c.hint} style={{
      display: 'inline-block', marginTop: '6px', fontSize: '10px', fontWeight: 800,
      letterSpacing: '0.08em', textTransform: 'uppercase', color: 'white', background: c.color, padding: '3px 10px',
    }}>{c.label}</span>
  );
}

function RuleDetails({ rule }) {
  const verified = rule.source && rule.source.status === 'read';
  const reference = String((rule.source && rule.source.reference) || '').split(' - ')[0].split('. ')[0];
  const small = { fontSize: '13px', marginTop: '6px', opacity: 0.85 };
  return (
    <div style={{ padding: '12px 0', borderTop: '1px solid var(--color-border)' }}>
      <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
        <strong style={{ fontSize: '14px' }}>{rule.title}</strong>
        <span style={{
          fontSize: '10px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em',
          color: 'white', background: SEVERITY_COLORS[rule.severity] || 'var(--color-text)', padding: '2px 8px',
        }}>{rule.severity}</span>
        {!verified && (
          <span style={{ fontSize: '10px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em',
            border: '1px solid var(--color-warning)', color: 'var(--color-warning)', padding: '2px 8px' }}>
            Source not verified
          </span>
        )}
      </div>
      {rule.condition && <p style={{ ...small, fontStyle: 'italic' }}>{rule.condition}</p>}
      <p style={small}><strong>Why:</strong> {rule.why}</p>
      <p style={small}><strong>How to fix:</strong> {rule.how_to_fix}</p>
      {rule.source && (
        <p style={small}>
          <strong>Source:</strong>{' '}
          <a href={rule.source.url} target="_blank" rel="noreferrer">{reference || 'Open source'}</a>
        </p>
      )}
    </div>
  );
}

function WhyPanel({ rules, country }) {
  if (!rules || rules.length === 0) return null;
  return (
    <details style={{ marginTop: '8px' }}>
      <summary style={{
        cursor: 'pointer', fontSize: '12px', fontWeight: 800, textTransform: 'uppercase',
        letterSpacing: '0.08em', color: 'var(--color-accent)',
      }}>Why? ({country})</summary>
      {rules.map(r => <RuleDetails key={r.id} rule={r} />)}
    </details>
  );
}

function SymbolsBlock({ symbols }) {
  if (!symbols || symbols.length === 0) return null;
  return (
    <section className="py-20 border-b border-hairline-light bg-surface">
      <div className="swiss-grid">
        <div className="col-span-12">
          <h2 className="text-h2 mb-4">Symbols Detected</h2>
          <p className="text-lead opacity-60">
            Read from the label image by AI. Symbol names can be wrong, so please check them on the label.
          </p>
          <div style={{ marginTop: '16px', display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {symbols.map(s => (
              <span key={s.key} title={s.evidence} style={{
                fontSize: '12px', fontWeight: 700, padding: '6px 12px',
                border: '1px solid var(--color-border)', opacity: s.named_by_parser ? 1 : 0.7,
              }}>{s.name}</span>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

const UDI_BADGES = {
  verified:            { label: 'Verified in FDA GUDID',     color: 'var(--color-success)' },
  mismatch:            { label: 'Mismatch',                  color: 'var(--color-error)' },
  found_unchecked:     { label: 'Found in FDA GUDID',        color: 'var(--color-warning)' },
  not_found:           { label: 'Not found in GUDID',        color: 'var(--color-warning)' },
  invalid_check_digit: { label: 'Invalid UDI check digit',   color: 'var(--color-error)' },
  unparsed:            { label: 'UDI format not recognised', color: 'var(--color-warning)' },
  unavailable:         { label: 'GUDID unavailable',         color: 'var(--color-warning)' },
};

function ScannedImage({ url, file, scanId }) {
  // Prefer the private S3 copy (15-minute link); fall back to the local file if storage is off.
  const [localUrl, setLocalUrl] = useState(null);
  const [broken, setBroken] = useState(false);

  useEffect(() => {
    if (url || !file) return undefined;
    const objectUrl = URL.createObjectURL(file);
    setLocalUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [url, file]);

  const src = url || localUrl;
  const isPdf = file && file.type === 'application/pdf';
  if (!src) return null;

  return (
    <section className="py-20 border-b border-hairline-light bg-surface">
      <div className="swiss-grid">
        <div className="col-span-12">
          <span className="text-xs-bold text-accent mb-4 block">
            Scanned Label{scanId ? ` · Scan #${scanId}` : ''}
          </span>
          {isPdf || broken ? (
            <a href={src} target="_blank" rel="noreferrer" className="text-lead">Open the uploaded file</a>
          ) : (
            <img
              src={src}
              alt="Uploaded label"
              onError={() => setBroken(true)}
              style={{ maxWidth: '100%', maxHeight: '480px', border: '1px solid var(--color-hairline, #ddd)' }}
            />
          )}
          <p style={{ fontSize: '12px', opacity: 0.6, marginTop: '12px' }}>
            {url ? 'Loaded from private storage. This link expires in 15 minutes.' : 'Preview of your upload (storage is not enabled on this server).'}
          </p>
        </div>
      </div>
    </section>
  );
}

function UdiCheck({ check }) {
  if (!check || check.status === 'no_udi') return null;
  const badge = UDI_BADGES[check.status] || { label: check.status, color: 'var(--color-text)' };
  const parts = check.parts || {};
  const gudid = check.gudid || {};
  const checkNote = parts.gtin_check_ok === true ? ' (check digit OK)'
    : parts.gtin_check_ok === false ? ' (check digit invalid)' : '';
  const rows = [
    ['GTIN / DI', parts.gtin ? `${parts.gtin}${checkNote}` : null],
    ['Expiry', parts.expiry],
    ['Production date', parts.production_date],
    ['Lot', parts.lot],
    ['Serial', parts.serial],
    ['Problems', (parts.errors || []).join('; ')],
    ['GUDID brand', gudid.brandName],
    ['GUDID company', gudid.companyName],
  ].filter(([, value]) => value);

  return (
    <section className="py-20 border-b border-hairline-light bg-surface">
      <div className="swiss-grid">
        <div className="col-span-12">
          <h2 className="text-h2 mb-4">UDI Verification</h2>
          <span style={{
            display: 'inline-block', fontSize: '12px', fontWeight: 800, letterSpacing: '0.08em',
            textTransform: 'uppercase', color: 'white', background: badge.color, padding: '6px 14px',
          }}>
            {badge.label}
          </span>
          <p className="text-lead opacity-60" style={{ marginTop: '16px' }}>{check.message}</p>
          {rows.length > 0 && (
            <div style={{ marginTop: '16px' }}>
              {rows.map(([name, value]) => (
                <div key={name} className="font-mono text-sm" style={{ padding: '6px 0', borderTop: '1px solid var(--color-border)' }}>
                  <span style={{ display: 'inline-block', width: '180px', opacity: 0.5 }}>{name}</span>
                  {value}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

const LoadingScreen = ({ label }) => (
  <div className="swiss-grid pt-48 pb-64">
    <div className="col-span-12 text-center">
      <div className="loading-line mb-8"></div>
      <h2 className="text-h2 opacity-20">{label}</h2>
    </div>
  </div>
);

const ErrorScreen = ({ msg }) => (
  <div className="swiss-grid pt-48 pb-64">
    <div className="col-span-12 text-center">
      <h2 className="text-h2 text-error mb-4">Process Interrupted.</h2>
      <p className="text-lead opacity-60">{msg}</p>
      <button className="btn-primary mt-12" onClick={() => window.history.back()}>Go Back</button>
    </div>
  </div>
);