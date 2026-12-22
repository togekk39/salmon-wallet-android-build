import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AppState, DeviceEventEmitter, Platform } from 'react-native';

import { onMwaSessionStart } from '../mwa/session-open';
import {
  isSeedVaultScreenOpen,
  onSeedVaultScreensClosed,
  SEED_VAULT_CLOSE_SETTLE_MS,
} from '../seed-vault/bridge';

export const RETURN_GRACE_MS = 15_000;

// This controller belongs to the main wallet only. It cannot unlock an account.
// The native guard covers screen-off and elapsed time while JS timers are paused.
export function watchBackground(
  android: boolean,
  lock: () => void,
  cover: (hidden: boolean) => void
) {
  let previous = AppState.currentState;
  let away: { start: number; wall: number } | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let settle: ReturnType<typeof setTimeout> | undefined;

  function clear() {
    clearTimeout(timer);
    clearTimeout(settle);
    away = null;
  }
  function expire() {
    clear();
    lock();
  }
  function remaining() {
    if (!away) return 0;
    const elapsed = performance.now() - away.start;
    const wall = Date.now() - away.wall;
    if (!(elapsed >= 0 && wall >= 0)) return 0;
    return RETURN_GRACE_MS - Math.max(elapsed, wall);
  }
  function checkTime() {
    if (!away) return;
    const ms = remaining();
    if (!(ms > 0)) expire();
    else timer = setTimeout(checkTime, Math.ceil(ms));
  }

  const change = AppState.addEventListener('change', (next) => {
    const was = previous;
    previous = next;
    if (next === 'active') {
      // A suspended JS timer need never have run. Check before exposing the stack.
      if (away && !(remaining() > 0)) expire();
      clear();
      cover(false);
    } else if (
      next === 'background' &&
      (was === 'active' || was === 'inactive') &&
      !isSeedVaultScreenOpen()
    ) {
      if (!android) return expire();
      if (away) return;
      away = { start: performance.now(), wall: Date.now() };
      cover(true);
      checkTime();
    }
  });
  const native = android
    ? DeviceEventEmitter.addListener('salmonAndroidLock', (reason: string) => {
        // A native deadline applies only to the matching absence. Device lock
        // and destruction also invalidate an interrupted or covered session.
        if (reason !== 'timeout' || away) expire();
      })
    : undefined;
  const stopMwa = onMwaSessionStart(expire);
  const stopVault = onSeedVaultScreensClosed(() => {
    clearTimeout(settle);
    settle = setTimeout(() => {
      if (AppState.currentState !== 'active' && !isSeedVaultScreenOpen()) expire();
    }, SEED_VAULT_CLOSE_SETTLE_MS);
  });
  return () => {
    clear();
    change.remove();
    native?.remove();
    stopMwa();
    stopVault();
  };
}

export function useBackgroundLock(enabled: boolean, lockAccounts: () => Promise<void>) {
  const [covered, setCovered] = useState(false);
  const lock = useRef(lockAccounts);
  useLayoutEffect(() => {
    lock.current = lockAccounts;
  }, [lockAccounts]);

  useEffect(() => {
    if (!enabled) {
      setCovered(false);
      return;
    }
    let requested = false;
    function expire() {
      if (requested) return;
      requested = true;
      // lockAccounts sets locked synchronously before removing the in-memory key.
      void lock.current().catch(() => {
        requested = false;
        setCovered(true);
      });
    }
    const dispose = watchBackground(Platform.OS === 'android', expire, setCovered);
    // Account setup or an unlock can finish after an activity has left the screen.
    if (AppState.currentState === 'background' && !isSeedVaultScreenOpen()) expire();
    return dispose;
  }, [enabled]);
  return enabled && covered;
}
