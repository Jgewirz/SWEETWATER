import React, { useEffect, useRef, useState } from 'react';
import { View, Text, StyleSheet, Animated } from 'react-native';

export type TileState = 'empty' | 'tbd' | 'correct' | 'present' | 'absent';

interface TileProps {
  letter: string;
  state: TileState;
  position?: number;
}

const COLORS: Record<TileState, { bg: string; border: string }> = {
  empty: { bg: '#121213', border: '#3a3a3c' },
  tbd: { bg: '#121213', border: '#565758' },
  correct: { bg: '#538d4e', border: '#538d4e' },
  present: { bg: '#b59f3b', border: '#b59f3b' },
  absent: { bg: '#3a3a3c', border: '#3a3a3c' },
};

export function Tile({ letter, state, position = 0 }: TileProps) {
  const scaleAnim = useRef(new Animated.Value(1)).current;
  const [displayState, setDisplayState] = useState<TileState>(state);
  const [isFlipping, setIsFlipping] = useState(false);
  const prevStateRef = useRef<TileState>(state);

  // Pop animation when letter is entered
  useEffect(() => {
    if (letter && state === 'tbd') {
      Animated.sequence([
        Animated.timing(scaleAnim, {
          toValue: 1.08,
          duration: 50,
          useNativeDriver: true,
        }),
        Animated.timing(scaleAnim, {
          toValue: 1,
          duration: 50,
          useNativeDriver: true,
        }),
      ]).start();
    }
  }, [letter]);

  // Handle state change with delay for reveal animation
  useEffect(() => {
    const wasUnrevealed = prevStateRef.current === 'tbd' || prevStateRef.current === 'empty';
    const isNowRevealed = state === 'correct' || state === 'present' || state === 'absent';

    let timeoutId: NodeJS.Timeout | undefined;

    if (wasUnrevealed && isNowRevealed) {
      // Delay color change based on position for wave effect
      const delay = position * 300;
      timeoutId = setTimeout(() => {
        setDisplayState(state);
      }, delay);
    } else {
      setDisplayState(state);
    }

    prevStateRef.current = state;

    // CLEANUP: Clear timeout if component unmounts before animation completes
    // This prevents "Can't perform state update on unmounted component" errors
    return () => {
      if (timeoutId) {
        clearTimeout(timeoutId);
      }
    };
  }, [state, position]);

  const colors = COLORS[displayState];

  return (
    <Animated.View
      style={[
        styles.tile,
        {
          transform: [{ scale: scaleAnim }],
          backgroundColor: colors.bg,
          borderColor: letter ? colors.border : COLORS.empty.border,
        },
      ]}
    >
      <Text style={styles.letter}>{letter.toUpperCase()}</Text>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  tile: {
    width: 56,
    height: 56,
    margin: 3,
    justifyContent: 'center',
    alignItems: 'center',
    borderWidth: 2,
  },
  letter: {
    fontSize: 30,
    fontWeight: 'bold',
    color: '#ffffff',
  },
});
