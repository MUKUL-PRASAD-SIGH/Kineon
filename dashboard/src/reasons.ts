/** Plain words for each reason the scorer withholds a window (see backend/app/sense/score.py). A refused window is
 *  shown with its reason, never as a zero. Twins: Swift ScoreText, Kotlin ScoreDisplay. */
export const REASONS: Record<string, string> = {
  no_motion_signal: 'The watch is not picking up movement. It may be loose or off the wrist.',
  voluntary_movement: 'The patient was moving their arm, so tremor could not be measured.',
  uncertain_activity: 'The model could not tell this movement apart from tremor, so it was not scored.',
  motion_artefact_or_noise: 'The signal was too noisy to trust.',
  sensor_saturated: 'The movement was too strong for the sensor.',
  sample_rate_too_low: 'The sensor was too slow for this reading.',
  window_too_short: 'The reading was too short.',
  malformed_data: 'The reading could not be read.',
}

/** Short labels for tables and charts. */
export const SHORT_REASONS: Record<string, string> = {
  no_motion_signal: 'No movement (off wrist?)',
  voluntary_movement: 'Voluntary movement',
  uncertain_activity: 'Model not sure',
  motion_artefact_or_noise: 'Noisy signal',
  sensor_saturated: 'Sensor saturated',
  sample_rate_too_low: 'Sensor too slow',
  window_too_short: 'Too short',
  malformed_data: 'Unreadable',
}
