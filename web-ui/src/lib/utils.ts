export const formatSeconds = (seconds: number) => {
  return [
    [Math.floor(seconds / 31536000), "y"],
    [Math.floor((seconds % 31536000) / 86400), "d"],
    [Math.floor(((seconds % 31536000) % 86400) / 3600), "h"],
    [Math.floor((((seconds % 31536000) % 86400) % 3600) / 60), "m"],
    [Math.round((((seconds % 31536000) % 86400) % 3600) % 60), "s"],
  ]
    .map(([c, t]) => (c ? `${c}${t}` : ""))
    .join("");
};

export const clamp = (num: number, min: number, max: number): number =>
  num < min ? min : num > max ? max : num;

// Adapted from https://stackoverflow.com/questions/27205018/multiply-2-matrices-in-javascript
export const matrixProd = (A: number[][], B: number[][]): number[][] =>
  A.map((row, i) =>
    B[0].map((_, j) =>
      row.reduce((acc, _, n) =>
        acc + A[i][n] * B[n][j], 0
      )
    )
  )

export const smoothSeriesCenteredWindow = (arr: number[], windowSize: number) => {
  if (windowSize <= 1) return [...arr];

  const smoothed = [];
  const halfWindow = Math.floor(windowSize / 2);

  for (let i = 0; i < arr.length; i++) {
    const start = Math.max(0, i - halfWindow);
    const end = Math.min(arr.length - 1, i + halfWindow);
    
    let sum = 0;
    let count = 0;

    for (let j = start; j <= end; j++) {
      const row = arr[j];
      if (row !== undefined) {
        sum += row;
        count++;
      }
    }

    smoothed.push((count > 0) ? sum / count : 0);
  }

  return smoothed;
}