import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import App from './App'

it('renders the Unshwn heading', () => {
  expect(renderToStaticMarkup(<App />)).toMatch(/<h1[^>]*>Unshwn<\/h1>/)
})
