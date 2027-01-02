import { inject, provide, shallowRef, type InjectionKey } from "vue";

type Ask = (title: string, message: string, action: string) => Promise<boolean>;
const key: InjectionKey<Ask> = Symbol("confirmation");
export function useConfirmation() {
  // The legacy editor mounts Releases without the knowledge workspace.
  return inject(key, async (title, message) =>
    window.confirm(title + "\n" + message),
  );
}
export function provideConfirmation() {
  const question = shallowRef<{
    title: string;
    message: string;
    action: string;
    answer: (value: boolean) => void;
  }>();
  const ask: Ask = (title, message, action) =>
    new Promise((resolve) => {
      question.value = {
        title,
        message,
        action,
        answer(value) {
          question.value = undefined;
          resolve(value);
        },
      };
    });
  provide(key, ask);
  return { ask, question };
}
