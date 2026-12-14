// Globals provided by CKAN's base JS bundle.

/**
 * The object a CKAN JS module's methods run on: CKAN's own members (`el`,
 * `options`, `sandbox`, ...) plus whatever the module stores on it, e.g.
 * `this.manager`.
 */
interface CkanModuleInstance {
    el: any;
    options: any;
    sandbox: any;
    [key: string]: any;
}

/** What a `ckan.module()` factory returns; its methods get `this: CkanModuleInstance`. */
type CkanModuleDefinition = Record<string, any> & ThisType<CkanModuleInstance>;

declare const ckan: {
    module(name: string, factory: ($: any) => CkanModuleDefinition): void;
    [key: string]: any;
};
