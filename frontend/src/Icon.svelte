<script module lang="ts">
  /** Drawn on a square of 24, with strokes only. */
  const PATHS = {
    layers: 'M12 3 3 8l9 5 9-5-9-5ZM3 12.5l9 5 9-5M3 17l9 5 9-5',
    chevron: 'm7 10 5 5 5-5',
    facts: 'M5 5h14v10h-7l-4 4v-4H5z',
    proofs: 'M12 3 4.5 6v5.5c0 4.6 3.1 7.7 7.5 9.5 4.4-1.8 7.5-4.9 7.5-9.5V6L12 3Zm-3.3 9 2.4 2.4 4.4-4.6',
    colours: 'M12 3.5a8.5 8.5 0 1 0 0 17c1.6 0 2.1-1 1.7-2.2-.5-1.6.4-2.8 2-2.8h1.6c2 0 3.2-1.4 3.2-3.4 0-4.8-3.8-8.6-8.5-8.6ZM8 12.2v.1M10 8.3v.1M14.5 8.3v.1',
    minus: 'M5 12h14',
    plus: 'M5 12h14M12 5v14',
    expand: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
    reduce: 'M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5',
    close: 'm6 6 12 12M18 6 6 18',
    back: 'M19 12H5m6-6-6 6 6 6',
    centre: 'M12 2v4M12 18v4M2 12h4M18 12h4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z',
    leave: 'M10 4H5v16h5M14 8l4 4-4 4M18 12H9',
    search: 'M11 4.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM16 16l4.5 4.5',
    document: 'M14 3H6v18h12V7l-4-4Zm0 0v4h4M9 12h6M9 16h6',
    paths: 'M6 4a2 2 0 1 0 0 4 2 2 0 0 0 0-4ZM18 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4ZM8 6h8a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h8',
    place: 'M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11Zm0-13.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z',
    fan: 'M3 18a9 9 0 0 1 18 0M7.5 18a4.5 4.5 0 0 1 9 0M12 9v4.5M5.6 11.6l3.2 3.2M18.4 11.6l-3.2 3.2',
    flow: 'M12 21v-6c0-4-6-3-6-7.5V3M12 15c0-4 6-3 6-7.5V3',
    filter: 'M4 7h16M7 12h10M10 17h4',
    reading: 'M12 6.5C10 5 7 4.4 3.5 4.8v13.4c3.5-.4 6.5.2 8.5 1.7 2-1.5 5-2.1 8.5-1.7V4.8C17 4.4 14 5 12 6.5Zm0 0v13.4',
    info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 11v5.5M12 7.5v.2',
    turn: 'M19.5 12a7.5 7.5 0 1 1-2.6-5.7M17.5 2.8v4h-4',
    compare: 'M4 5h7v14H4zM13 5h7v14h-7z',
    left: 'm14.5 5-7 7 7 7',
    right: 'm9.5 5 7 7-7 7',
    camera: 'M4 8h3.5L9 5.5h6L16.5 8H20v11H4zM12 10a3.3 3.3 0 1 0 0 6.6 3.3 3.3 0 0 0 0-6.6Z',
    news: 'M12 3.5 13.9 9l5.6 2-5.6 2L12 18.5 10.1 13l-5.6-2 5.6-2L12 3.5ZM19 16.5v4M17 18.5h4',
    clock: 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM12 7.5V12l3 2',
    research: 'M4 6h16M4 11h6M4 16h5M15.5 11a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7ZM18.2 17.2l2.3 2.3',
    up: 'M12 19V5m-6 6 6-6 6 6',
    down: 'M12 5v14m-6-6 6 6 6-6',
    pause: 'M9 6v12M15 6v12',
    play: 'M8 5.5v13l10.5-6.5L8 5.5Z',
    edit: 'M4.5 19.5l1-4L16 5l3 3L8.5 18.5l-4 1ZM13.5 7.5l3 3',
    menu: 'M5 7h14M5 12h14M5 17h14',
    list: 'M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.1M4.5 12h.1M4.5 17.5h.1',
    round: 'M12 6a6 6 0 1 0 0 12 6 6 0 0 0 0-12Z',
    lock: 'M6 11h12v9H6zM8.5 11V7.5a3.5 3.5 0 0 1 7 0V11M12 14.5v2',
    cut: 'M7 4v13h13M4 7h13v13',
    check: 'm5 12.5 4.5 4.5L19 7.5',
  }
  export type IconName = keyof typeof PATHS
</script>

<script lang="ts">
  let { name }: { name: IconName } = $props()
</script>

<svg viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[name]} /></svg>

<style>
  svg {
    flex: none;
    width: 18px;
    height: 18px;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.6;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
</style>
