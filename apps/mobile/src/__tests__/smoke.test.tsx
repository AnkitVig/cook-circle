import { describe, expect, it } from '@jest/globals';
import { render, screen } from '@testing-library/react-native';
import { Text } from 'react-native';

describe('test harness', () => {
  it('renders a React Native component', async () => {
    await render(<Text>CookCircle</Text>);
    expect(screen.getByText('CookCircle')).toBeTruthy();
  });
});
