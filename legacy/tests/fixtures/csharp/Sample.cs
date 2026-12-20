using System;

namespace GoldenFixture
{
    /// <summary>Single line summary</summary>
    public class Svc
    {
        /// <summary>Computes a * b</summary>
        public int Count { get; set; }

        public Svc(int initial)
        {
            Count = initial;
        }

        public int Evaluate(object input, bool flag)
        {
            int acc = 0;
            do
            {
                acc++;
            } while (flag && acc < 1);

            try
            {
                acc += Helper(acc);
            }
            catch (Exception)
            {
                acc = -1;
            }

            var mapped = acc switch
            {
                > 0 => 1,
                _ => 0
            };

            switch (input)
            {
                case int n when n > 0:
                    mapped += n;
                    break;
            }

            return mapped;
        }

        private int Helper(int v) => v + 1;
    }
}
