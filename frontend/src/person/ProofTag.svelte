<script lang="ts">
  import { PROOFS, type Proof } from '../ancestry'

  let { proof }: { proof: Proof | 'candidat' } = $props()
</script>

<span class="tag {proof}">{proof === 'candidat' ? 'piste' : PROOFS[proof]}</span>

<style>
  .tag {
    display: inline-block;
    padding: 1px 9px;
    border: 1px solid transparent;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--tint, var(--surface-active)) 60%);
    color: color-mix(in srgb, var(--ink), var(--ink-soft) 40%);
    font-size: 12px;
    font-weight: 400;
    white-space: nowrap;
  }

  .prouve,
  .connu {
    --tint: var(--grandparent-2);
  }

  .probable {
    --tint: var(--grandparent-3);
  }

  .recit {
    --tint: var(--grandparent-1);
  }

  .sans_source,
  .candidat {
    border: 1px dashed color-mix(in srgb, var(--ink-soft), transparent 40%);
    background: none;
  }
</style>
