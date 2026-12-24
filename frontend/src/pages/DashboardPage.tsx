import { useEffect } from 'react';
import { useLocation } from 'react-router';
import { DeckSheet, DeckStyle, Missions, useDeck } from '../components/ControlDeck';

/** Missions, reports and connected apps, on a page of their own. */
export function DashboardPage() {
  const deck = useDeck();
  const { setView, setOpen } = deck;
  const { state } = useLocation() as { state: { report?: string; apps?: boolean } | null };
  useEffect(() => {
    setView(state?.apps ? 'apps' : 'reports');
    if (state?.report) setOpen(state.report);
  }, [state, setView, setOpen]);
  return (
    <div className="dk-page">
      <DeckStyle />
      <section className="dk-new" aria-label="New mission"><h1>Missions</h1><Missions deck={deck} /></section>
      <DeckSheet deck={deck} page />
    </div>
  );
}
