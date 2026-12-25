import { render, screen, fireEvent } from '@testing-library/react';
import Home from './Home';

// The Home page animates with GSAP and ScrollTrigger, which need a real browser. The tests only
// look at what the page shows, so the animation library is replaced by do-nothing versions.
// (Plain functions, not jest.fn(): Create React App resets jest.fn() mocks before every test.)
jest.mock('gsap', () => ({
  gsap: {
    registerPlugin: () => {},
    context: () => ({ revert: () => {} }),
    from: () => {},
    to: () => {},
    fromTo: () => {},
  },
}));
jest.mock('gsap/ScrollTrigger', () => ({ ScrollTrigger: {} }));

// The page only needs "navigate" from the router. A stand-in (virtual, so it works with any
// react-router-dom version, which Jest cannot always load) lets the tests see where it would go.
const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate }), { virtual: true });

// The top menu is not what is being tested here.
jest.mock('../components/Navbar', () => () => <nav>menu</nav>);

// The device list comes from the backend (GET /devices). Each test sets up its own answer.
const DEVICES = [
  { name: 'Thermometer', category: 'Diagnostic' },
  { name: 'Syringe', category: 'Drug Delivery' },
  { name: 'Blood Pressure Monitor', category: 'Diagnostic' },
];

function backendAnswers() {
  global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(DEVICES) });
}

function backendIsDown() {
  global.fetch = () => Promise.reject(new Error('network down'));
}

test('the Home page shows the device search box', async () => {
  backendAnswers();
  render(<Home />);
  expect(screen.getByPlaceholderText(/search a device/i)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Search' })).toBeInTheDocument();
  await screen.findByRole('option', { name: 'Syringe' });
});

test('the Home page offers camera, gallery and document upload', async () => {
  backendAnswers();
  render(<Home />);
  expect(screen.getByRole('button', { name: /camera scan/i })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /gallery upload/i })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /document upload/i })).toBeInTheDocument();
  await screen.findByRole('option', { name: 'Syringe' });
});

test('the device type list is filled from the backend', async () => {
  backendAnswers();
  render(<Home />);
  expect(screen.getByLabelText(/device type/i)).toBeInTheDocument();
  expect(await screen.findByRole('option', { name: 'Syringe' })).toBeInTheDocument();
  expect(screen.getByRole('option', { name: 'Thermometer' })).toBeInTheDocument();
  expect(screen.queryByRole('option', { name: 'X-Ray Machine' })).not.toBeInTheDocument();
});

test('searching for an unknown device lists the supported ones and goes nowhere', async () => {
  backendAnswers();
  render(<Home />);
  await screen.findByRole('option', { name: 'Syringe' });
  fireEvent.change(screen.getByPlaceholderText(/search a device/i), { target: { value: 'Toaster' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(screen.getByText(/"Toaster" was not found in the device registry/i)).toBeInTheDocument();
  expect(screen.getByText(/Supported devices include: Thermometer, Syringe, Blood Pressure Monitor\./)).toBeInTheDocument();
  expect(mockNavigate).not.toHaveBeenCalled();
});

test('searching for a known device opens its results page', async () => {
  backendAnswers();
  render(<Home />);
  await screen.findByRole('option', { name: 'Syringe' });
  fireEvent.change(screen.getByPlaceholderText(/search a device/i), { target: { value: 'syringe' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(mockNavigate).toHaveBeenCalledWith('/results?q=Syringe');
});

test('when the backend cannot be reached the page says so instead of searching', async () => {
  backendIsDown();
  render(<Home />);
  expect(await screen.findByText(/device list could not be loaded/i)).toBeInTheDocument();
  fireEvent.change(screen.getByPlaceholderText(/search a device/i), { target: { value: 'Syringe' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(screen.getByText(/device list has not loaded yet/i)).toBeInTheDocument();
  expect(mockNavigate).not.toHaveBeenCalled();
});

test('there is no leftover "learn react" text', async () => {
  backendAnswers();
  render(<Home />);
  expect(screen.queryByText(/learn react/i)).not.toBeInTheDocument();
  await screen.findByRole('option', { name: 'Syringe' });
});

test('the page makes no claims the app cannot back up', async () => {
  backendAnswers();
  render(<Home />);
  expect(screen.queryByText(/99\.9%/)).not.toBeInTheDocument();
  expect(screen.queryByText(/24,000/)).not.toBeInTheDocument();
  expect(screen.queryByText(/cryptographically/i)).not.toBeInTheDocument();
  expect(screen.queryByText(/real-time/i)).not.toBeInTheDocument();
  await screen.findByRole('option', { name: 'Syringe' });
});