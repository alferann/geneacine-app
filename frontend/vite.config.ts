import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [svelte()],
  // opening.js: named after its content as the others, and among the files of the login
  // page. The build warns that it is not a module: the page would not wait for one.
  html: { additionalAssetSources: { script: { srcAttributes: ['src'], filter: ({ attributes }) => !('type' in attributes) } } },
  build: {
    rolldownOptions: { input: ['index.html', 'connexion.html'] },
    // Tells the server which files the login page needs: the others stay closed.
    manifest: true,
    // The content security policy refuses the data: addresses.
    assetsInlineLimit: 0,
  },
})
