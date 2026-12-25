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

test('the Home page shows the device search box', () => {
  render(<Home />);
  expect(screen.getByPlaceholderText(/search a device/i)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Search' })).toBeInTheDocument();
});

test('the Home page offers camera, gallery and document upload', () => {
  render(<Home />);
  expect(screen.getByRole('button', { name: /camera scan/i })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /gallery upload/i })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /document upload/i })).toBeInTheDocument();
});

test('the optional device type list is on the page', () => {
  render(<Home />);
  expect(screen.getByLabelText(/device type/i)).toBeInTheDocument();
  expect(screen.getByRole('option', { name: 'Syringe' })).toBeInTheDocument();
});

test('searching for an unknown device shows a clear message and goes nowhere', () => {
  render(<Home />);
  fireEvent.change(screen.getByPlaceholderText(/search a device/i), { target: { value: 'Toaster' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(screen.getByText(/"Toaster" was not found in the device registry/i)).toBeInTheDocument();
  expect(mockNavigate).not.toHaveBeenCalled();
});

test('searching for a known device opens its results page', () => {
  render(<Home />);
  fireEvent.change(screen.getByPlaceholderText(/search a device/i), { target: { value: 'syringe' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(mockNavigate).toHaveBeenCalledWith('/results?q=Syringe');
});

test('there is no leftover "learn react" text', () => {
  render(<Home />);
  expect(screen.queryByText(/learn react/i)).not.toBeInTheDocument();
});