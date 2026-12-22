import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useCircles, useCirclesAvailable, useCreateGathering } from '@/data/social-circle';
import {
  DEFAULT_START,
  isFuture,
  KIND_EMOJI,
  neighbourhoodOk,
  startFrom,
} from '@/features/gathering-model';
import { PeoplePicker, type Picked } from '@/features/people-picker';
import { DateTimeStepper } from '@/features/stepper';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, TextField } from '@/ui/kit';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  OptionCard,
  Screen,
  SectionTitle,
  Stepper,
  Txt,
} from '@/ui/primitives';
import { space } from '@/ui/theme';

type Kind = 'potluck' | 'lunch' | 'dinner';
type Course = 'main' | 'side' | 'dessert' | 'drinks' | 'other';
type Slot = { course: Course; label: string };

const COURSES: Course[] = ['main', 'side', 'dessert', 'drinks', 'other'];

/**
 * Plan a gathering in one screen (spec 020 FR-010..FR-013): what, when, where, how many, who
 * brings what, and who's invited. The exact address goes only to accepted guests (T58); everyone
 * else sees the neighbourhood.
 */
export default function NewGatheringScreen() {
  const { t } = useTranslation();
  const create = useCreateGathering();
  const key = useActionKey();
  const circlesOn = useCirclesAvailable();
  const circles = useCircles();
  const [kind, setKind] = useState<Kind>('potluck');
  const [title, setTitle] = useState('');
  const [details, setDetails] = useState('');
  const [when, setWhen] = useState(DEFAULT_START);
  const [neighbourhood, setNeighbourhood] = useState('');
  const [address, setAddress] = useState('');
  const [limit, setLimit] = useState(8);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [course, setCourse] = useState<Course>('main');
  const [slotText, setSlotText] = useState('');
  const [circleId, setCircleId] = useState<string | null>(null);
  const [people, setPeople] = useState<Picked[]>([]);
  const [error, setError] = useState<string | null>(null);

  const start = startFrom(when.dayOffset, when.minutes);
  const future = isFuture(start);
  const hoodOk = neighbourhood.trim() === '' || neighbourhoodOk(neighbourhood);
  const ready =
    title.trim() && address.trim() && neighbourhood.trim() && hoodOk && future && !create.isPending;

  const addSlot = () => {
    const label = slotText.trim();
    if (!label || slots.length >= 30) return;
    setSlots((s) => [...s, { course, label }]);
    setSlotText('');
  };

  const submit = async () => {
    if (!ready) return;
    setError(null);
    const body = {
      kind,
      title: title.trim(),
      details: details.trim() || null,
      starts_at: start.toISOString(),
      neighbourhood: neighbourhood.trim(),
      address: address.trim(),
      guest_limit: limit,
      circle_id: circleId,
      invite_user_ids: people.map((p) => p.userId),
      slots,
    };
    try {
      const g = await create.mutateAsync({ body, key: key.for(signatureOf(body)) });
      key.succeeded();
      router.replace({ pathname: '/gatherings/[id]', params: { id: g.id } });
    } catch (e) {
      setError(
        isApiError(e, 'neighbourhood_too_precise')
          ? t('gatherings.hoodTooPrecise')
          : isApiError(e, 'not_a_friend')
            ? t('share.mustFollowYouGeneric')
            : isApiError(e, 'not_circle_member')
              ? t('share.notInCircle')
              : isApiError(e, 'invalid_time')
                ? t('gatherings.pastTime')
                : isApiError(e, 'name_not_allowed')
                  ? t('circles.nameNotAllowed')
                  : t('errors.saveFailed'),
      );
    }
  };

  const myCircles = circles.data?.circles ?? [];

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <SectionTitle>{t('gatherings.whatKind')}</SectionTitle>
      <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
        {(['potluck', 'lunch', 'dinner'] as const).map((k) => (
          <OptionCard
            key={k}
            mode="radio"
            emoji={KIND_EMOJI[k]}
            title={t(`gatherings.kind_${k}`)}
            description={t(`gatherings.kindDesc_${k}`)}
            selected={kind === k}
            onPress={() => setKind(k)}
          />
        ))}
      </View>

      <TextField
        label={t('gatherings.titleLabel')}
        hint={t('gatherings.titleHint')}
        value={title}
        onChangeText={setTitle}
        maxLength={80}
      />

      <SectionTitle>{t('gatherings.when')}</SectionTitle>
      <DateTimeStepper dayOffset={when.dayOffset} minutes={when.minutes} onChange={setWhen} />
      {!future ? <Txt tone="muted">{t('gatherings.pastTime')}</Txt> : null}

      <SectionTitle hint={t('gatherings.whereHint')}>{t('gatherings.where')}</SectionTitle>
      <TextField
        label={t('gatherings.neighbourhood')}
        hint={t('gatherings.neighbourhoodHint')}
        error={hoodOk ? null : t('gatherings.hoodTooPrecise')}
        value={neighbourhood}
        onChangeText={setNeighbourhood}
        maxLength={60}
      />
      <TextField
        label={t('gatherings.address')}
        hint={t('gatherings.addressHint')}
        value={address}
        onChangeText={setAddress}
        maxLength={200}
      />

      <Stepper
        label={t('gatherings.guestLimit')}
        value={limit}
        onChange={setLimit}
        min={1}
        max={50}
      />

      <SectionTitle hint={t('gatherings.slotsHint')}>{t('gatherings.whoBrings')}</SectionTitle>
      <ChipRow>
        {COURSES.map((c) => (
          <Chip
            key={c}
            mode="radio"
            label={t(`gatherings.course_${c}`)}
            selected={course === c}
            onPress={() => setCourse(c)}
          />
        ))}
      </ChipRow>
      <TextField
        label={t('gatherings.slotLabel')}
        value={slotText}
        onChangeText={setSlotText}
        maxLength={60}
        onSubmitEditing={addSlot}
      />
      <Button
        variant="secondary"
        icon="➕"
        label={t('gatherings.addSlot')}
        disabled={!slotText.trim()}
        onPress={addSlot}
      />
      {slots.map((s, i) => (
        <Card
          key={`${s.label}-${i}`}
          style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
          <Txt style={{ flex: 1 }}>{`${t(`gatherings.course_${s.course}`)}: ${s.label}`}</Txt>
          <Button
            variant="ghost"
            label={t('common.remove')}
            accessibilityLabel={t('share.removeDish', { name: s.label })}
            onPress={() => setSlots((cur) => cur.filter((_, j) => j !== i))}
          />
        </Card>
      ))}

      <SectionTitle>{t('gatherings.whoInvited')}</SectionTitle>
      {circlesOn && myCircles.length > 0 ? (
        <>
          <Txt variant="label">{t('gatherings.inviteCircle')}</Txt>
          <ChipRow>
            {myCircles.map((c) => (
              <Chip
                key={c.id}
                label={c.name}
                selected={circleId === c.id}
                onPress={() => setCircleId(circleId === c.id ? null : c.id)}
              />
            ))}
          </ChipRow>
        </>
      ) : null}
      <PeoplePicker selected={people} onChange={setPeople} />
      <Txt variant="caption" tone="muted">
        {t('gatherings.linkLater')}
      </Txt>

      <TextField
        label={t('gatherings.details')}
        value={details}
        onChangeText={setDetails}
        maxLength={1000}
        multiline
      />

      {error ? (
        <Banner tone="caution" icon="⚠️">
          {error}
        </Banner>
      ) : null}
      <Button
        label={t('gatherings.create')}
        disabled={!ready}
        onPress={submit}
        style={{ marginTop: space.md }}
      />
    </Screen>
  );
}
