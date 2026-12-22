/**
 * SeedWarningScreen — the recovery-phrase consequences, as a step of its own.
 *
 * This copy used to be the first step *inside* the create screen, sharing a
 * route with the phrase it warns about. The product owner's reasoning for
 * pulling it out: "psicológicamente, si muestro una pantalla para esto doy a
 * entender que es importante." A warning that shares a screen with the thing
 * it warns about reads as boilerplate; a warning that costs its own step reads
 * as a gate.
 *
 * So the copy is not shortened — the loss and theft consequences stand intact
 * — and it is not squeezed alongside anything. It gets `body`, which is the
 * flexible slot and the only one that scrolls, and the create flow gains a
 * step: warning, phrase, confirm, password.
 *
 * It must not be skippable by reflex, so the action stays disabled until the
 * warning has actually been scrolled to its end. Advancing costs a deliberate
 * act rather than a thumb landing on a button that was already under it.
 */

import {
  borderRadius,
  borderWidth,
  componentSizes,
  generateMnemonic,
  usePendingPhrase,
  spacing,
  fontFamilyNative,
  fontScaleCap,
  fontSize,
  lineHeight,
  s,
  type Semantic,
} from '@salmon/shared';
import { WarningIcon } from '../../src/icons';
import {
  OnboardingLayout,
  OnboardingTitle,
  PrimaryButton,
  SecondaryButton,
  ScreenHeader,
} from '../../src/components';
import { useSemantic, useThemedStyles } from '../../src/theme/useThemedStyles';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Alert,
  Pressable,
  ScrollView,
  View,
  StyleSheet,
  Text,
  type LayoutChangeEvent,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';

/** Slop, in px, so a scroll that stops a hair short of the end still counts. */
const END_SLOP = 8;

export default function SeedWarningScreen() {
  const { t } = useTranslation();
  const styles = useThemedStyles(stylesFor);
  const semantic = useSemantic();
  const [wordCount, setWordCount] = useState<12 | 24>(24);
  const pending = usePendingPhrase();
  const busy = useRef(false);
  const [saving, setSaving] = useState(false);
  const focus = useRef(0);
  const [read, setRead] = useState(false);
  const viewportHeight = useRef(0);
  const contentHeight = useRef(0);

  // Back from Networks discards an abandoned phrase, just like the display route.
  // No secret goes into navigation params, persistent preferences or the clipboard.
  useFocusEffect(
    useCallback(() => {
      busy.current = false;
      setSaving(false);
      void pending.clear();
      return () => {
        focus.current += 1;
      };
    }, [pending])
  );

  const backUpLater = async () => {
    if (!read || busy.current) return;
    const session = focus.current;
    busy.current = true;
    setSaving(true);
    try {
      await pending.stash(generateMnemonic(wordCount === 12 ? 128 : 256));
      if (session === focus.current) {
        router.push({ pathname: '/(auth)/networks', params: { type: 'create' } });
      }
    } catch {
      if (session !== focus.current) return;
      busy.current = false;
      setSaving(false);
      await pending.clear();
      Alert.alert(t('general.error'), t('wallet.create.retryPhrase'));
    }
  };

  /** Copy that fits without scrolling has already been shown in full. */
  const settleIfWholeCopyVisible = useCallback(() => {
    if (viewportHeight.current === 0 || contentHeight.current === 0) return;
    if (contentHeight.current <= viewportHeight.current + END_SLOP) setRead(true);
  }, []);

  const handleLayout = useCallback(
    (event: LayoutChangeEvent) => {
      viewportHeight.current = event.nativeEvent.layout.height;
      settleIfWholeCopyVisible();
    },
    [settleIfWholeCopyVisible]
  );

  const handleContentSize = useCallback(
    (_width: number, height: number) => {
      contentHeight.current = height;
      settleIfWholeCopyVisible();
    },
    [settleIfWholeCopyVisible]
  );

  const handleScroll = useCallback((event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, contentSize, layoutMeasurement } = event.nativeEvent;
    if (contentOffset.y + layoutMeasurement.height >= contentSize.height - END_SLOP) setRead(true);
  }, []);

  return (
    <OnboardingLayout
      testID="seed-warning-screen"
      variant="content"
      /*
        Bedrock: the narrowed Bedrock Rule (owner, 2026-08-18) keeps the whole
        seed EXHIBITION — this warning, the display, the validation — on the
        opaque ground, matching the DOM twin, which already painted this step
        bedrock. Only recover (seed ENTRY) left the rule.
      */
      backgroundColor={semantic.surface.bedrock}
      float
      chrome={
        <ScreenHeader onBack={router.back} stepIndicator={{ totalSteps: 4, currentStep: 1 }} />
      }
      /*
        The warning glyph, in the mark slot the fish used to hold — the fish
        stays on welcome and the lock only. The gate names itself: this step
        exists to be read as a warning, so it wears one.
      */
      mark={<WarningIcon size={componentSizes.logoSizeSmall} color={semantic.text.primary} />}
      title={<OnboardingTitle>{t('wallet.create.messageTitle')}</OnboardingTitle>}
      body={
        <ScrollView
          testID="seed-warning-body"
          onLayout={handleLayout}
          onContentSizeChange={handleContentSize}
          onScroll={handleScroll}
          scrollEventThrottle={64}
          showsVerticalScrollIndicator
          contentContainerStyle={styles.bodyContent}
        >
          <Text style={styles.body} maxFontSizeMultiplier={fontScaleCap.chrome}>
            {t('wallet.create.messageBody')}
          </Text>
          <Text style={styles.lengthTitle} maxFontSizeMultiplier={fontScaleCap.chrome}>
            {t('wallet.create.phraseLength')}
          </Text>
          <View style={styles.choices} accessibilityRole="radiogroup">
            {([12, 24] as const).map((length) => {
              const selected = wordCount === length;
              const label = t('wallet.create.phraseWords', { length });
              return (
                <Pressable
                  key={length}
                  testID={`seed-length-${length}`}
                  disabled={saving}
                  accessibilityRole="radio"
                  accessibilityLabel={label}
                  accessibilityState={{ checked: selected }}
                  onPress={() => setWordCount(length)}
                  style={[styles.choice, selected && styles.selected]}
                >
                  <View style={[styles.radio, selected && styles.radioOn]}>
                    {selected && <View style={styles.dot} />}
                  </View>
                  <Text
                    style={[styles.choiceLabel, selected && styles.activeLabel]}
                    maxFontSizeMultiplier={fontScaleCap.chrome}
                  >
                    {label}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        </ScrollView>
      }
      secondary={
        <SecondaryButton
          onPress={backUpLater}
          disabled={!read || saving}
          testID="seed-backup-later"
        >
          {t('wallet.create.backUpLater')}
        </SecondaryButton>
      }
      action={
        <PrimaryButton
          onPress={() =>
            router.push({ pathname: '/(auth)/create', params: { wordCount: String(wordCount) } })
          }
          disabled={!read || saving}
          testID="seed-warning-continue-button"
        >
          {t('wallet.create.showPhrase')}
        </PrimaryButton>
      }
    />
  );
}

const stylesFor = (t: Semantic) =>
  StyleSheet.create({
    bodyContent: {
      flexGrow: 1,
      justifyContent: 'center',
    },
    lengthTitle: {
      marginTop: spacing.xl,
      marginBottom: spacing.md,
      color: t.text.primary,
      fontSize: s(fontSize.body),
      fontFamily: fontFamilyNative.medium,
      textAlign: 'center',
    },
    choices: {
      flexDirection: 'row',
      gap: spacing.sm,
      paddingBottom: spacing.sm,
    },
    choice: {
      flex: 1,
      minHeight: 48,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      padding: spacing.sm,
      gap: spacing.sm,
      borderWidth: borderWidth.thin,
      borderRadius: borderRadius.md,
      borderColor: t.border.raised,
    },
    selected: {
      borderColor: t.accent.ink,
      backgroundColor: t.surface.raised,
    },
    radio: {
      width: 18,
      height: 18,
      borderRadius: borderRadius.full,
      borderColor: t.text.secondary,
      borderWidth: borderWidth.thin,
      alignItems: 'center',
      justifyContent: 'center',
    },
    radioOn: { borderColor: t.accent.ink },
    dot: { width: 10, height: 10, borderRadius: borderRadius.full, backgroundColor: t.accent.ink },
    choiceLabel: {
      flexShrink: 1,
      fontFamily: fontFamilyNative.medium,
      fontSize: s(fontSize.body),
      color: t.text.secondary,
    },
    activeLabel: { color: t.text.primary },
    body: {
      color: t.text.secondary,
      fontFamily: fontFamilyNative.regular,
      fontSize: s(fontSize.bodyLg),
      lineHeight: fontSize.bodyLg * lineHeight.normal,
      textAlign: 'center',
    },
  });
